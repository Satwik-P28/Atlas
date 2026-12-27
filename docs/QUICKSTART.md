# Quickstart

Try the installed package locally without an AI API key, paid market data, Node.js or a database server.

> **Experimental beta.** This quickstart targets `v0.3.0-beta.2` (`0.3.0b2`). The beta.2 package is
> not published yet; `0.3.0b1` is the latest published package until the next release is built and
> certified. The demo includes clearly labelled **synthetic** data, and a verified certificate
> proves internal consistency and source identity, not economic correctness. See
> [known limitations](KNOWN_LIMITATIONS.md).

## 1. Install Python 3.12 or newer

Check your version with `python --version`. On Windows, use `py -3.12` instead of `python` to create the environment if necessary.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "atlas-quant[terminal]==0.3.0b2"
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install "atlas-quant[terminal]==0.3.0b2"
.\\.venv\\Scripts\\Activate.ps1
```

If PowerShell blocks activation, use `.\\.venv\\Scripts\\atlas.exe` instead of `atlas` in the commands below.

## 2. Run the demo

```bash
atlas demo --db-path var/demo.db
atlas serve --db-path var/demo.db
```

These commands are for the installed package; the wheel bundles the built frontend and demo
fixtures, so it needs no Node.js. In a source checkout, add `--fixtures <repo>/fixtures` to
`atlas demo`, build the frontend once with `npm --prefix web ci && npm --prefix web run build`,
then pass `--web-dist web/dist` to `atlas serve`.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The demo creates a database and exits; the second command runs the web interface. Stop it with Ctrl+C.

## 3. Verify your first answer

1. Open **Answers**.
2. Select **Atlas Demonstration Industries, Inc. (synthetic)**, **gross profit**, period **2023**.
3. Choose **Build certificate**, then **Verify independently**.

Inspect the source, calculation and verification status. The demo includes synthetic figures and archived SEC data. A verified certificate does not prove economic correctness.

## Next steps

- [Import real SEC filings](../QUICKSTART_REFERENCE.md#5-ingest-real-filings-network-optional) (network and identifying SEC User-Agent required).
- [Connect an MCP assistant](MCP_GUIDE.md) (use the same demo database; read-only by default).
- [Explore the user guide](USER_GUIDE.md).
- [Contribute](../CONTRIBUTING.md).

## Problems?

- **Command not found:** activate the virtual environment or invoke the executable inside it.
- **Port already in use:** try `atlas serve --db-path var/demo.db --port 8001`.
- **Demo cannot find fixtures:** in a source checkout, pass `--fixtures <repo>/fixtures`; the wheel bundles the fixtures.
- **Missing frontend:** install the published wheel, or in a source checkout build it once with `npm --prefix web ci && npm --prefix web run build` and pass `--web-dist web/dist` to `atlas serve`.
- **Still stuck?** See [troubleshooting](TROUBLESHOOTING.md) or [report an issue](https://github.com/Satwik-P28/Atlas/issues/new/choose).

Keep the unauthenticated server on loopback. See [known limitations](KNOWN_LIMITATIONS.md) and the [full quickstart reference](../QUICKSTART_REFERENCE.md) for installation extras, data ingestion and verification.
