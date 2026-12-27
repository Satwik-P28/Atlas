"""The landing page demo must show exactly what Atlas returns for the committed fixtures."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "launch"


def test_workspace_data_is_current_atlas_output():
    done = subprocess.run([sys.executable, "scripts/build_site_workspace.py", "--check"],
                          cwd=ROOT, text=True, capture_output=True, check=False)
    assert done.returncode == 0, (
        f"{done.stderr}\nRun scripts/build_site_workspace.py and review the diff.")


def test_page_checks_the_committed_certificate_fixture():
    script = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    fixture = ROOT / "fixtures" / "certificate_walkthrough"
    source = (fixture / "snapshots" / "0000000031-24-000099.html").read_text(encoding="utf-8")
    template = re.search(r"const page = v => `(.*?)`;", script, re.S).group(1)
    assert template.replace("${v}", "34,229") == source
    pinned = re.search(r"const PIN = '([0-9a-f]{64})'", script).group(1)
    assert pinned in (fixture / "manifest.json").read_text(encoding="utf-8")


def test_repository_links_on_the_page_resolve():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for path in re.findall(r"Satwik-P28/Atlas/blob/main/([^\"#]+)", html):
        assert (ROOT / path).is_file(), path
    for path in re.findall(r"(?:href|src)=\"((?:assets|fonts|data)/[^\"]+)\"", html):
        assert (SITE / path).is_file(), path
