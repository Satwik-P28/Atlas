"""Provider keys stay private: where they may live, and where they must never appear."""

from __future__ import annotations

import copy
import json
import logging
import os
import pickle

import pytest

from atlas.cli import main
from atlas.core import credentials
from atlas.core.credentials import CredentialError, redact_url, require, resolve, status
from atlas.open_data.transport import DownloadResult, TransportError

SECRET = "s3cr3t-VALUE-0123456789"


def _file(tmp_path, body, mode=0o600):
    path = tmp_path / "credentials.json"
    path.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    path.chmod(mode)
    return path


def test_environment_wins_over_the_file(tmp_path):
    path = _file(tmp_path, {"eia": "file-value-1234"})
    assert resolve("eia", env={}, path=path).source == "file"
    found = resolve("eia", env={"ATLAS_EIA_API_KEY": SECRET}, path=path)
    assert (found.source, found.reveal()) == ("environment", SECRET)


def test_no_key_is_a_normal_state(tmp_path):
    missing = tmp_path / "none.json"
    assert resolve("bls", env={}, path=missing) is None
    with pytest.raises(CredentialError) as caught:
        require("eia", env={}, path=missing)
    assert "ATLAS_EIA_API_KEY" in caught.value.context["hint"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o660])
def test_a_file_others_can_read_is_refused(tmp_path, mode):
    with pytest.raises(CredentialError, match="private"):
        resolve("eia", env={}, path=_file(tmp_path, {"eia": SECRET}, mode))


@pytest.mark.skipif(os.name != "posix", reason="POSIX links")
def test_a_link_is_refused(tmp_path):
    link = tmp_path / "link.json"
    link.symlink_to(_file(tmp_path, {"eia": SECRET}))
    with pytest.raises(CredentialError):
        resolve("eia", env={}, path=link)


def test_a_file_inside_a_git_repository_is_refused(tmp_path):
    (tmp_path / ".git").mkdir()
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    with pytest.raises(CredentialError, match="Git repository"):
        resolve("eia", env={}, path=_file(nested, {"eia": SECRET}))


@pytest.mark.parametrize("value", [
    "short", "has a space inside", "line\nbreak-123456", "tab\tseparated-1", "x" * 513,
    "ключ-ключ-ключ", 12345678])
def test_a_malformed_key_is_refused_without_being_repeated(tmp_path, value):
    with pytest.raises(CredentialError) as caught:
        resolve("eia", env={}, path=_file(tmp_path, {"eia": value}))
    assert str(value) not in str(caught.value)


@pytest.mark.parametrize("body", [
    f"{{{SECRET}", f'["{SECRET}"]', {SECRET: "pasted-as-a-name"}, "[" * 60_000])
def test_a_damaged_file_does_not_leak_its_content(tmp_path, body):
    with pytest.raises(CredentialError) as caught:
        resolve("eia", env={}, path=_file(tmp_path, body))
    assert SECRET not in str(caught.value) and SECRET not in json.dumps(caught.value.to_dict())
    # A traceback must not print the parser's own message, which can quote the file.
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None or caught.value.__suppress_context__


def test_a_credential_never_renders_its_value():
    found = resolve("eia", env={"ATLAS_EIA_API_KEY": SECRET})
    record = logging.LogRecord("x", 20, "f", 1, "key %s", (found,), None)
    rendered = [repr(found), str(found), f"{found}", f"{found:>80}", "%s" % found,
                record.getMessage(), json.dumps({"k": found}, default=str)]
    assert not any(SECRET in text for text in rendered)
    for operation in (pickle.dumps, copy.deepcopy):
        with pytest.raises(TypeError):
            operation(found)


def test_status_reports_no_key_and_no_length(tmp_path):
    path = _file(tmp_path, {"fred": SECRET})
    report = status(env={"ATLAS_EIA_API_KEY": SECRET + "x"}, path=path)
    text = json.dumps(report)
    assert SECRET not in text and str(len(SECRET)) not in {str(v) for r in report["providers"]
                                                           for v in r.values()}
    state = {row["provider"]: row["source"] for row in report["providers"]}
    assert (state["eia"], state["fred"], state["bls"]) == ("environment", "file", None)


def test_command_line_prints_no_key_and_creates_no_database(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ATLAS_FINNHUB_API_KEY", SECRET)
    monkeypatch.setenv(credentials.CREDENTIALS_FILE_VARIABLE, str(tmp_path / "none.json"))
    target = tmp_path / "atlas.db"
    for arguments in (["--db", str(target), "keys"], ["--db", str(target), "--json", "keys"]):
        assert main(arguments) == 0
        captured = capsys.readouterr()
        assert SECRET not in captured.out + captured.err
    assert not target.exists()


@pytest.mark.parametrize("url", [
    f"https://api.eia.gov/v2/x/data?api_key={SECRET}&frequency=monthly",
    f"https://api.eia.gov/v2/x/data?Api_key={SECRET}",
    f"https://api.census.gov/data/2020/dec?get=NAME&key={SECRET}",
    f"https://apps.bea.gov/api/data?UserID={SECRET}&method=GetData",
    f"https://host/x?a=1&api%5Fkey={SECRET}", f"https://user:{SECRET}@host/x",
    f"https://host/x?token={SECRET}#part"])
def test_urls_are_masked_in_text_errors_and_results(url):
    assert SECRET not in redact_url(url)
    error = TransportError(f"network failure for {url}: timed out", url=url)
    assert SECRET not in str(error) and SECRET not in error.url and "timed out" in str(error)
    result = DownloadResult(url=url, final_url=url, status=200, path=None, bytes_downloaded=1,
                            sha256=None)
    assert SECRET not in json.dumps(result.to_dict())


@pytest.mark.parametrize("spec", [item for item in credentials.PROVIDERS.values()
                                  if item.placement == "query"], ids=lambda item: item.provider)
def test_every_declared_url_key_is_masked(spec):
    assert SECRET not in redact_url(f"https://host/x?a=1&{spec.parameter}={SECRET}")


def test_ordinary_urls_are_unchanged():
    for url in ("https://data.sec.gov/submissions/CIK0000320193.json",
                "https://host/x?page%5Bsize%5D=5&sort=-date", "https://host/x?monkey=1&keys=2"):
        assert redact_url(url) == url
