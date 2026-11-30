"""Archive-level contract for the built wheel and sdist.

The packaged-registry defect was not a bug in ``Registry.load``; it was a bug in what the
archive contained. A source checkout always had ``data/open_data/registry.json``, so every
test passed while every installed wheel failed. These tests read the built artifacts
themselves and assert the bytes shipped to a user, which is the only place that defect is
visible.

They are skipped when no artifact has been built, and the skip reason says so: a missing
``dist/`` is not evidence that the archive is correct.
"""

from __future__ import annotations

import hashlib
import os
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REGISTRY = ROOT / "data" / "open_data" / "registry.json"
REGISTRY_MEMBER = "atlas/open_data/_data/registry.json"


def _dist() -> Path:
    return Path(os.environ.get("ATLAS_DIST", ROOT / "dist"))


def _wheels() -> list[Path]:
    directory = _dist()
    found = sorted(directory.glob("*.whl")) or sorted(directory.rglob("*.whl"))
    return found


def _sdists() -> list[Path]:
    directory = _dist()
    return sorted(directory.glob("*.tar.gz")) or sorted(directory.rglob("*.tar.gz"))


@pytest.fixture(scope="module")
def wheel() -> Path:
    found = _wheels()
    if not found:
        pytest.skip(f"no wheel in {_dist()}; build it with scripts/build_release_artifacts.py "
                    "to run the archive contract")
    return found[0]


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def test_the_wheel_ships_the_reviewed_registry_byte_for_byte(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        assert REGISTRY_MEMBER in names, (
            f"{wheel.name} has no {REGISTRY_MEMBER}; an installed wheel cannot resolve the "
            "dataset registry and every `atlas data` command fails outside a checkout"
        )
        shipped = archive.read(REGISTRY_MEMBER)
    assert _sha256(shipped) == _sha256(SOURCE_REGISTRY.read_bytes()), (
        "the packaged registry differs from the reviewed source file; the two must be "
        "byte-identical or the licence source of truth is ambiguous"
    )


def test_the_registry_member_is_declared_as_package_data() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = project["tool"]["setuptools"]["package-data"]
    assert "_data/*.json" in package_data.get("atlas.open_data", []), (
        "atlas.open_data/_data/*.json is not declared in package-data, so a build that stages "
        "the registry can still omit it from the wheel"
    )


def test_the_wheel_contains_no_bytecode_tests_or_bulk_data(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    problems = [name for name in names
                if name.endswith((".pyc", ".pyo"))
                or "/tests/" in name
                or name.startswith("tests/")
                or name.startswith("data/")]
    assert not problems, f"the wheel ships files that do not belong in a distribution: {problems}"
    assert any(name.endswith(".dist-info/licenses/LICENSE") or name.endswith("LICENSE")
               for name in names), "the wheel does not ship its licence text"


def test_every_declared_package_data_pattern_ships_a_member(wheel: Path) -> None:
    """A package-data entry that matches nothing is a silent lie.

    ``atlas = ["py.typed", ...]`` was declared while no ``src/atlas/py.typed`` existed, so the
    wheel shipped no PEP 561 marker and nothing reported it. Every declared pattern must now
    match at least one member of the built wheel.
    """
    from fnmatch import fnmatch

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = project["tool"]["setuptools"]["package-data"]
    with zipfile.ZipFile(wheel) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
    unmatched: list[str] = []
    for package, patterns in declared.items():
        prefix = package.replace(".", "/") + "/"
        for pattern in patterns:
            target = prefix + pattern
            if not any(fnmatch(name, target) for name in names):
                unmatched.append(f"{package}: {pattern}")
    assert not unmatched, (
        f"package-data declares patterns that ship nothing: {unmatched}"
    )


def test_the_wheel_carries_the_demo_fixtures_it_needs_to_run_offline(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert any(name.startswith("atlas/_demo_fixtures/") for name in names), (
        "`atlas demo` must work from an installed wheel, so the demonstration fixtures are "
        "part of the package data"
    )


def test_the_sdist_carries_the_registry_a_wheel_can_be_built_from() -> None:
    """An sdist that lacks the staged registry rebuilds a wheel with the original defect.

    setuptools ships ``package_data`` in the sdist, so the member appears under
    ``src/atlas/open_data/_data/``. Asserting that exact member matters: a wheel built from
    this sdist copies package data verbatim and never runs ``stage_registry``.
    """
    found = _sdists()
    if not found:
        pytest.skip(f"no sdist in {_dist()}; build it to run this check")
    import tarfile

    with tarfile.open(found[0]) as archive:
        names = archive.getnames()
        member = next((name for name in names
                       if name.endswith("src/atlas/open_data/_data/registry.json")), None)
        assert member is not None, (
            "the sdist has no staged registry, so `pip install atlas_quant-*.tar.gz` rebuilds a "
            "wheel whose `atlas data` commands raise FileNotFoundError"
        )
        extracted = archive.extractfile(member)
        assert extracted is not None
        payload = extracted.read()
    assert _sha256(payload) == _sha256(SOURCE_REGISTRY.read_bytes())
