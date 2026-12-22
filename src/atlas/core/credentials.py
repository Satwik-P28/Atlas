"""Bring-your-own-key configuration for data providers.

Atlas ships no key and needs none for its core features. A user may add their own free key for
a provider; this module finds it, keeps it out of output, and states what the provider allows.

Rules:

* A key comes from an environment variable or from one private JSON file. The variable wins.
* The file must be a regular file that only its owner can read, outside any Git repository.
  Anything else is refused, because the usual way to leak a key is to commit or share a file.
* A :class:`Credential` never prints its value. Callers use :meth:`Credential.reveal` at the
  moment they build a request.
* Some providers accept a key only in the URL, so URLs are passed through :func:`redact_url`
  before they reach a log, an error or the database.
"""

from __future__ import annotations

import json
import os
import stat
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .errors import ValidationError

CREDENTIALS_FILE_VARIABLE = "ATLAS_CREDENTIALS_FILE"
_MAX_FILE_BYTES = 64 * 1024
_MASK = "REDACTED"

#: Query parameters that carry a secret at one of the declared providers, or commonly elsewhere.
_SECRET_PARAMETERS = frozenset({
    "api_key", "apikey", "api-key", "key", "token", "access_token", "userid", "registrationkey",
})


class CredentialError(ValidationError):
    """A key is malformed or stored where Atlas refuses to read it."""

    code = "credential_error"


@dataclass(frozen=True, slots=True)
class ProviderKey:
    """How one provider identifies a caller, and what a user should know first."""

    provider: str
    name: str
    variable: str
    required: bool
    placement: str  # header | query | body
    parameter: str
    without_key: str
    terms: str


#: Declaring a provider here adds no adapter. ``docs/API_KEYS.md`` gives the sources.
PROVIDERS: dict[str, ProviderKey] = {item.provider: item for item in (
    ProviderKey(
        "bls", "US Bureau of Labor Statistics", "ATLAS_BLS_API_KEY", False, "body",
        "registrationkey", "Works with lower limits: 25 queries a day, 10 years each.",
        "Public data. 500 queries a day with a key."),
    ProviderKey(
        "census", "US Census Bureau", "ATLAS_CENSUS_API_KEY", True, "query", "key",
        "Not available. Census requires a key for every query.",
        "An application must show the Census non-endorsement notice."),
    ProviderKey(
        "eia", "US Energy Information Administration", "ATLAS_EIA_API_KEY", True, "query",
        "api_key", "Not available through the API.",
        "Do not alter EIA content and still name EIA as the source."),
    ProviderKey(
        "fred", "FRED and ALFRED", "ATLAS_FRED_API_KEY", True, "header", "Authorization",
        "Not used. Take the same series from BLS, BEA or Treasury.",
        "FRED's terms prohibit storing, caching or archiving its content. Atlas stores what it "
        "cites, so it has no FRED adapter and none is planned."),
    ProviderKey(
        "finnhub", "Finnhub", "ATLAS_FINNHUB_API_KEY", True, "header", "X-Finnhub-Token",
        "Not available.", "Free plan is for personal use. 60 calls a minute."),
    ProviderKey(
        "twelve_data", "Twelve Data", "ATLAS_TWELVEDATA_API_KEY", True, "header",
        "Authorization", "Not available.",
        "Free plan is not licensed for commercial use, display to others or redistribution. "
        "Its terms require deleting the data when the plan ends. 8 credits a minute, 800 a day."),
    ProviderKey(
        "tiingo", "Tiingo", "ATLAS_TIINGO_API_KEY", True, "header", "Authorization",
        "Not available.", "Personal and internal use; no redistribution. 50 requests an hour, "
        "1,000 a day."),
    ProviderKey(
        "bea", "US Bureau of Economic Analysis", "ATLAS_BEA_API_KEY", True, "query", "UserID",
        "Not available through the API.", "An application must show the BEA non-endorsement "
        "notice. 100 requests a minute."),
)}


class Credential:
    """A secret value that does not appear in ``repr``, ``str``, formatting or JSON."""

    __slots__ = ("provider", "source", "_value")

    def __init__(self, provider: str, source: str, value: str) -> None:
        self.provider, self.source, self._value = provider, source, value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return f"Credential(provider={self.provider!r}, source={self.source!r}, value={_MASK})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce__(self) -> Any:
        raise TypeError("a credential cannot be serialized")


def default_credentials_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    explicit = env.get(CREDENTIALS_FILE_VARIABLE)
    if explicit:
        return Path(explicit).expanduser()
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "atlas" / "credentials.json"


def _clean(provider: str, value: Any, *, source: str) -> str:
    if not isinstance(value, str):
        raise CredentialError("a key must be text", provider=provider, source=source)
    text = value.strip()
    # A pasted key with a space, newline or control character would otherwise be sent as a
    # broken header, or inject a second one.
    if not 8 <= len(text) <= 512 or any(not 33 <= ord(char) <= 126 for char in text):
        raise CredentialError(
            "a key must be 8 to 512 printable ASCII characters without spaces",
            provider=provider, source=source)
    return text


def _read_file(path: Path) -> dict[str, Any]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise CredentialError(
            "cannot open the credentials file; it must be a regular file, not a link",
            path=str(path), reason=exc.strerror) from exc
    with os.fdopen(descriptor, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise CredentialError("the credentials file is not a regular file", path=str(path))
        if os.name == "posix" and (info.st_mode & 0o077 or info.st_uid != os.geteuid()):
            raise CredentialError(
                "the credentials file must belong to you and be private; run: chmod 600 on it",
                path=str(path), mode=oct(info.st_mode & 0o777))
        body = handle.read(_MAX_FILE_BYTES + 1)
    parent = path.absolute().parent
    if any((folder / ".git").exists() for folder in (parent, *parent.parents)):
        raise CredentialError(
            "the credentials file is inside a Git repository, where it could be committed",
            path=str(path))
    if len(body) > _MAX_FILE_BYTES:
        raise CredentialError("the credentials file is too large", path=str(path))
    try:
        document = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        # The parser's message can quote the content, so it is not repeated.
        raise CredentialError("the credentials file is not valid JSON", path=str(path)) from None
    if not isinstance(document, dict):
        raise CredentialError("the credentials file must be a JSON object", path=str(path))
    unknown = len(set(document) - set(PROVIDERS))
    if unknown:
        # The names are not repeated: a user may have pasted a key as a name.
        raise CredentialError(
            "the credentials file names a provider Atlas does not know",
            path=str(path), unknown=unknown, supported=sorted(PROVIDERS))
    return document


def resolve(provider: str, *, env: Mapping[str, str] | None = None,
            path: Path | None = None) -> Credential | None:
    """Return the caller's key, or ``None`` when none is configured."""
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise CredentialError(
            "unknown provider", provider=provider, supported=sorted(PROVIDERS))
    env = os.environ if env is None else env
    raw = env.get(spec.variable)
    if raw is not None and raw.strip():
        return Credential(provider, "environment",
                          _clean(provider, raw, source=spec.variable))
    document = _read_file(default_credentials_path(env) if path is None else path)
    if document.get(provider) in (None, ""):
        return None
    return Credential(provider, "file", _clean(provider, document[provider], source="file"))


def require(provider: str, **options: Any) -> Credential:
    found = resolve(provider, **options)
    if found is None:
        spec = PROVIDERS[provider]
        raise CredentialError(
            f"{spec.name} needs your own API key", provider=provider,
            hint=f"set {spec.variable}, or add it to the credentials file")
    return found


def status(*, env: Mapping[str, str] | None = None, path: Path | None = None) -> dict[str, Any]:
    """What is configured. Never contains a key, its length or any part of it."""
    env = os.environ if env is None else env
    location = default_credentials_path(env) if path is None else path
    rows = []
    for spec in PROVIDERS.values():
        problem = None
        try:
            found = resolve(spec.provider, env=env, path=location)
        except CredentialError as exc:
            found, problem = None, exc.message
        rows.append({
            "provider": spec.provider,
            "name": spec.name,
            "variable": spec.variable,
            "configured": found is not None,
            "source": found.source if found else None,
            "key_required": spec.required,
            "without_key": spec.without_key,
            "terms": spec.terms,
            "problem": problem,
        })
    return {
        "schema": "atlas.credentials.status.v1",
        "file": str(location),
        "providers": rows,
        "note": "Configured means a well-formed key was found. It was not sent to the provider.",
    }


def redact_url(url: str) -> str:
    """Mask secret query parameters and any user information in a URL."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return _MASK
    netloc = parts.netloc
    if "@" in netloc:
        netloc = f"{_MASK}@{netloc.rsplit('@', 1)[1]}"
    pieces = []
    for piece in parts.query.split("&") if parts.query else []:
        name, separator, _value = piece.partition("=")
        secret = urllib.parse.unquote_plus(name).strip().lower() in _SECRET_PARAMETERS
        pieces.append(f"{name}={_MASK}" if separator and secret else piece)
    return urllib.parse.urlunsplit(
        (parts.scheme, netloc, parts.path, "&".join(pieces), parts.fragment))
