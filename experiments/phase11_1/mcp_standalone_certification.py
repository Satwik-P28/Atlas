#!/usr/bin/env python
"""Certify the MCP server from a base installation: no terminal extra, no Node, no frontend.

The question an MCP user actually asks is "what do I have to install". The answer this script
tests is "the wheel, and nothing else": no FastAPI, no Uvicorn, no Node.js, no built frontend.
It creates a fresh virtual environment, installs the built wheel with **no extras**, and then
drives a real stdio MCP session against ``atlas mcp``.

Covered: offline initialisation handshake, tool discovery, financial evidence retrieval,
financial model execution, refusal behaviour, and certificate verification.

    python experiments/phase11_1/mcp_standalone_certification.py --dist dist
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "atlas.release.mcp_standalone.v1"

#: A closed-form model: margin = gross_profit / revenue. Equation interface, no nodes.
MODEL_SPEC = {
    "schema_version": "atlas.model.v1",
    "name": "Gross margin",
    "version": "1.0.0",
    "interface": "equation",
    "inputs": [
        {"name": "gross_profit", "type": "Money[USD]", "required": True},
        {"name": "revenue", "type": "Money[USD]", "required": True},
    ],
    "equations": [{"name": "margin", "expr": "gross_profit / revenue"}],
    "outputs": {"margin": "pure"},
}


def venv_paths(environment: Path) -> tuple[Path, Path]:
    if os.name == "nt":
        return environment / "Scripts" / "python.exe", environment / "Scripts" / "atlas.exe"
    return environment / "bin" / "python", environment / "bin" / "atlas"


def clean_env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key not in {"PYTHONPATH", "PYTHONHOME", "ATLAS_DB"}}
    env["PYTHONUNBUFFERED"] = "1"
    return env


#: This report is published, so the build location must not travel in it: absolute interpreter
#: paths and the wheel path become placeholders.
_VENV_INTERPRETER = re.compile(r"[^\s\"']*[/\\](?:bin|Scripts)[/\\](python|atlas|pip)(\.exe)?")
_DISTRIBUTION = re.compile(r"[^\s\"']*[/\\]([^/\\\s\"']+\.(?:whl|tar\.gz))")


def public_command(command: Sequence[str]) -> list[str]:
    public: list[str] = []
    for part in command:
        text = _VENV_INTERPRETER.sub(r"<venv>/\1\2", str(part))
        text = _DISTRIBUTION.sub(r"\1", text)
        public.append(text)
    return public


def run(command: Sequence[str], *, cwd: Path, timeout: float = 600.0) -> dict[str, Any]:
    started = time.monotonic()
    completed = subprocess.run(list(command), cwd=cwd, capture_output=True, text=True,
                               env=clean_env(), timeout=timeout)
    return {"command": public_command(command), "exit": completed.returncode,
            "duration_s": round(time.monotonic() - started, 2),
            "stdout_tail": completed.stdout[-1200:], "stdout": completed.stdout,
            "stderr_tail": completed.stderr[-1200:],
            "ok": completed.returncode == 0}


class Session:
    """A minimal MCP client: one request in flight, answered by its id."""

    def __init__(self, atlas: Path, db: Path, cwd: Path) -> None:
        self.process = subprocess.Popen([str(atlas), "--db", str(db), "mcp"], cwd=cwd,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, bufsize=1,
                                        env=clean_env())
        self.transcript: list[dict[str, Any]] = []
        # The server dispatches tool calls concurrently, so a response can arrive before the
        # one requested earlier. Discarding a non-matching line would lose that answer, so
        # every response is buffered by id and matched later.
        self._buffer: dict[Any, dict[str, Any]] = {}

    def _read_until(self, request_id: int | None, timeout: float = 60.0) -> dict[str, Any] | None:
        if request_id is not None and request_id in self._buffer:
            return self._buffer.pop(request_id)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert self.process.stdout is not None
            line = self.process.stdout.readline()
            if not line:
                return self._buffer.pop(request_id, None) if request_id is not None else None
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if request_id is not None and payload.get("id") == request_id:
                return payload
            self._buffer[payload.get("id")] = payload
        return self._buffer.pop(request_id, None) if request_id is not None else None

    def request(self, method: str, params: dict[str, Any] | None = None,
                request_id: int = 0, timeout: float = 60.0) -> dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": request_id,
                                             "method": method,
                                             "params": params or {}}) + "\n")
        self.process.stdin.flush()
        response = self._read_until(request_id, timeout=timeout)
        entry = {"method": method, "id": request_id, "response": response}
        self.transcript.append(entry)
        return response or {}

    def notify(self, method: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.process.stdin.flush()
        self.transcript.append({"method": method, "notification": True})

    def call(self, name: str, arguments: dict[str, Any], request_id: int) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments}, request_id)

    def close(self) -> str:
        self.process.kill()
        self.process.wait(timeout=20)
        stderr = self.process.stderr.read() if self.process.stderr else ""
        return stderr[-2000:]


def _structured(response: dict[str, Any]) -> dict[str, Any]:
    return (response.get("result") or {}).get("structuredContent") or {}


def certify(wheel: Path, workdir: Path) -> dict[str, Any]:
    steps: dict[str, Any] = {}
    environment = workdir / "venv"
    venv.EnvBuilder(with_pip=True, clear=True).create(environment)
    python, atlas = venv_paths(environment)

    steps["install"] = run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                           "--quiet", str(wheel)], cwd=workdir, timeout=900)
    if not steps["install"]["ok"]:
        return {"steps": steps, "ok": False, "failures": ["the base wheel did not install"]}

    presence = run([str(python), "-c",
                    "import importlib.util as u, json;"
                    "print(json.dumps({n: bool(u.find_spec(n)) for n in "
                    "['fastapi','uvicorn','nodejs','sklearn','scipy','duckdb','pyarrow']}))"],
                   cwd=workdir)
    steps["presence"] = presence
    present = json.loads(presence["stdout_tail"]) if presence["ok"] else {}

    database = workdir / "demo.db"
    steps["demo"] = run([str(atlas), "--db", str(database), "demo", "--keep"], cwd=workdir,
                        timeout=900)

    node = shutil.which("node")
    steps["node_absent_from_path_probe"] = {"node_on_path": node is not None}

    session = Session(atlas, database, workdir)
    try:
        init = session.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                              "clientInfo": {"name": "standalone-cert",
                                                             "version": "1"}}, 1)
        session.notify("notifications/initialized")
        listing = session.request("tools/list", {}, 2)
        health = session.call("inspect_data_health", {}, 3)
        search = session.call("search_companies", {"q": "Apple", "limit": 1}, 4)
        tools = [item.get("name") for item in ((listing.get("result") or {}).get("tools") or [])]

        items = _structured(search).get("items") or []
        identifier = ""
        if items:
            securities = items[0].get("securities") or []
            tickers = (securities[0].get("tickers") if securities else None) or []
            identifier = (tickers[0].get("ticker") if tickers else None) or items[0].get("cik") or ""
        financials = session.call("get_company_financials",
                                  {"identifier": identifier, "statement": "income"}, 5)
        model = session.call("run_supported_model",
                             {"spec": MODEL_SPEC,
                              "inputs": {"gross_profit": 13229000000, "revenue": 34229000000}}, 6)
        # Refusals: a mutation without authorisation, and an unknown company. Both must come
        # back as structured errors, not as a traceback or a fabricated answer.
        mutation = session.call("run_supported_model",
                                {"spec": MODEL_SPEC,
                                 "inputs": {"gross_profit": 1, "revenue": 2},
                                 "persist": True}, 7)
        unknown = session.call("get_company_financials", {"identifier": "NOSUCHTICKER"}, 8)
        stderr = session.close()
    except Exception as exc:  # noqa: BLE001 - recorded, then reported as a failure
        stderr = f"{type(exc).__name__}: {exc}"
        session.close()
        steps["session_error"] = stderr

    certificate = workdir / "certificate"
    certificate.mkdir()
    source = ROOT / "fixtures" / "certificate_walkthrough"
    for name in ("certificate.json", "manifest.json"):
        if (source / name).is_file():
            shutil.copy2(source / name, certificate / name)
    shutil.copytree(source / "snapshots", certificate / "snapshots", dirs_exist_ok=True)
    steps["certificate"] = run([str(atlas), "--json", "verify-certificate",
                                str(certificate / "certificate.json"),
                                "--manifest", str(certificate / "manifest.json"),
                                "--snapshots", str(certificate / "snapshots"), "--strict"],
                               cwd=workdir)

    model_result = _structured(model)
    health_result = _structured(health)
    failures: list[str] = []
    if not (init.get("result") or {}).get("serverInfo"):
        failures.append("the initialisation handshake did not return serverInfo")
    if len(tools) < 12:
        failures.append(f"tool discovery returned {len(tools)} tools")
    # ``_structured`` returns only structuredContent, so the error flag is read from the
    # result envelope; checking it on the payload would always fail.
    if (health.get("result") or {}).get("isError") is not False:
        failures.append("inspect_data_health failed")
    if "integrity_check" not in health_result:
        failures.append("inspect_data_health returned no integrity_check")
    if not (financials.get("result") or {}).get("structuredContent"):
        failures.append("evidence retrieval returned nothing")
    if not model_result.get("run"):
        failures.append(f"model execution failed: {json.dumps(model_result)[:400]}")
    if (_structured(mutation).get("error") or {}).get("code") != "authorization_required":
        failures.append("an unauthorised mutation was not refused with authorization_required")
    unknown_result = unknown.get("result") or {}
    if not unknown_result.get("isError"):
        failures.append("an unknown company was answered instead of refused")
    try:
        level = json.loads(steps["certificate"].get("stdout") or "{}").get("level")
    except ValueError:
        level = None
    if level != "SOURCE_VERIFIED":
        failures.append(f"certificate verification returned {level!r} in a base install")
    for forbidden in ("fastapi", "uvicorn"):
        if present.get(forbidden):
            failures.append(f"{forbidden} is installed by a base install")

    return {
        "steps": steps,
        "mcp": {
            "server_name": ((init.get("result") or {}).get("serverInfo") or {}).get("name"),
            "protocol_version": (init.get("result") or {}).get("protocolVersion"),
            "tool_count": len(tools),
            "tools": tools,
            "health_keys": sorted(health_result.get("structuredContent") or {}),
            "identifier_used": identifier,
            "financials_schema": (_structured(financials).get("schema")),
            "model_run_keys": sorted(model_result.keys()),
            "model_outputs": model_result.get("run", {}).get("outputs")
            if isinstance(model_result.get("run"), dict) else None,
            "refusals": {
                "mutation": (_structured(mutation).get("error") or {}).get("code"),
                "unknown_company": (unknown.get("result") or {}).get("isError"),
            },
            "certificate_level": level,
            "stderr_tail": stderr,
        },
        "modules_present": present,
        "node": node,
        "failures": failures,
        "ok": not failures,
        "transcript": [entry for entry in session.transcript],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--out", type=Path,
                        default=ROOT / "artifacts" / "phase11_1" / "mcp_standalone.json")
    args = parser.parse_args(argv)
    dist = args.dist.resolve()
    wheels = sorted(dist.glob("*.whl")) or sorted(dist.rglob("*.whl"))
    if not wheels:
        print(f"no wheel under {dist}", file=sys.stderr)
        return 2
    workdir = Path(tempfile.mkdtemp(prefix="atlas-mcp-standalone-"))
    try:
        report = certify(wheels[0], workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    report.update({"schema": SCHEMA, "platform": platform.platform(),
                   "python": sys.version.split()[0], "wheel": wheels[0].name,
                   "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "policy": ("a base installation (no extras) must serve MCP over stdio: no "
                              "HTTP server, no Node, no frontend build")})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"mcp standalone: {'ok' if report['ok'] else 'FAILED'}")
    mcp = report.get("mcp") or {}
    print(f"  server={mcp.get('server_name')} protocol={mcp.get('protocol_version')} "
          f"tools={mcp.get('tool_count')} certificate={mcp.get('certificate_level')}")
    print(f"  modules={report.get('modules_present')} node={report.get('node')}")
    for failure in report.get("failures", []):
        print(f"  - {failure}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":  # pragma: no cover - experiment entry point
    raise SystemExit(main())
