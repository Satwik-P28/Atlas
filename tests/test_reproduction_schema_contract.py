"""The Phase 9.2 reproduction must track the current migration chain, not a frozen schema number.

Every migration added after 9.2 previously broke hosted CI in a way that looked like a
serialisation defect: ``scripts/reproduce_phase9_2.py`` asserted ``fresh_schema == 13``
while the chain had moved to 14. Reproducibility means "this build reproduces the package
on a database migrated by this build", so the script must compare against
``LATEST_VERSION``. These tests pin that contract; they execute the real script rather
than inspecting its source.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "reproduce_phase9_2.py"
ARTIFACT = ROOT / "artifacts" / "phase9_2_application.atlas"
FROZEN_REPRODUCTION = ROOT / "artifacts" / "phase9_2_reproduction.json"


def test_reproduction_script_runs_against_the_current_migration_chain(tmp_path: Path) -> None:
    if not ARTIFACT.is_file():
        pytest.skip("the committed Phase 9.2 application package is absent")
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    frozen_before = FROZEN_REPRODUCTION.read_bytes()
    frozen_sha256_before = hashlib.sha256(frozen_before).hexdigest()
    output = tmp_path / "phase9_2_reproduction.json"
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--output", str(output)],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr[-4000:]
    summary = json.loads(completed.stdout)
    assert summary["exit"] == 0
    assert summary["differences"] == {}

    sys.path.insert(0, str(ROOT / "src"))
    from atlas.storage.migrations import LATEST_VERSION

    written_bytes = output.read_bytes()
    written = json.loads(written_bytes)
    assert written["fresh_schema"] == LATEST_VERSION
    assert written["execution"]["reproduced"] is True
    assert written["execution"]["differences"] == {}
    # Byte-for-byte determinism: two temporary regenerations must match each other.
    # The frozen archived artifact is protected evidence and must remain unchanged.
    second = tmp_path / "phase9_2_reproduction_second.json"
    rerun = subprocess.run(
        [sys.executable, str(SCRIPT), "--output", str(second)],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert rerun.returncode == 0, rerun.stderr[-4000:]
    assert second.read_bytes() == written_bytes, "reproduction output is not byte-for-byte deterministic"
    assert FROZEN_REPRODUCTION.read_bytes() == frozen_before
    assert hashlib.sha256(FROZEN_REPRODUCTION.read_bytes()).hexdigest() == frozen_sha256_before
    assert frozen_sha256_before == hashlib.sha256(
        subprocess.run(
            ["git", "show", "HEAD:artifacts/phase9_2_reproduction.json"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout
    ).hexdigest()


def test_reproduction_script_does_not_pin_a_literal_schema_number() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert 'result["fresh_schema"] == LATEST_VERSION' in source
    assert "# Phase 9.2 application package on a clean schema-13" not in source
