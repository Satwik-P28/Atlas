# Standards compatibility matrix

The rule this matrix enforces: **implementing a field is not implementing a standard.** Each row
records the strongest claim Atlas can support today, the evidence for it, and what a stronger
claim would require. Claim levels are deliberately narrow:

| Level | Meaning |
| --- | --- |
| `validates` | Atlas runs a conformance/validation process defined by the standard and can report failures |
| `implements` | Atlas implements the data model or interface rules of the standard for the subset it handles |
| `uses` | Atlas uses identifiers, formats or types defined by the standard, without validating them |
| `consumes` | Atlas ingests artefacts produced under the standard without implementing it |
| `absent` | No implementation; the standard is relevant but unimplemented |

No row is `validates` except where a validation process was executed. Nothing in this document
is a certification, and no vendor has certified Atlas.

## 1. Financial reporting standards

| Standard | Edition / date | What Atlas does | Level | Evidence | Gap to a stronger claim |
| --- | --- | --- | --- | --- | --- |
| XBRL 2.1 | REC 2003-12-31 + errata 2013-02-20 | extracts facts, tags, units and contexts from archived SEC `companyfacts` payloads | `consumes` | `src/atlas/ingestion/sec_*.py`; evidence rows carry `taxonomy`, `source_concept`. Structural validation of 30 real filings with Arelle 2.47.5 (0 validation messages, 0 calculation inconsistencies) is an experiment, not an ingestion path — [XBRL_VALIDATION.md](XBRL_VALIDATION.md) | no DTS discovery, linkbase resolution, calculation/presentation validation, or taxonomy conformance check in the product; no DQC rule set |
| Inline XBRL 1.1 | REC 2013-11-18 + errata 2026-07-14 | the product does not read iXBRL documents; an experiment parses them with Arelle and measures 76.9% dimensional facts | `consumes` (experiment only) | `experiments/phase11_1/xbrl_corpus.py`, `artifacts/phase11_1/xbrl_corpus.json` | would need Arelle plus Transformation Registry 3 on the ingestion path, and a broken-document regression case |
| US GAAP Financial Reporting Taxonomy | 2026 GRT (SEC-accepted 2026-03-17) | uses `us-gaap:` concept names as they appear in payloads | `uses` | `docs/CONCEPTS.md`, concept registry | no taxonomy version pinning per filing, no extension-concept review, no FAF Authorized Uses notice handling |
| IFRS Accounting Taxonomy | 2025 (current for 2026 reporting) | none | `absent` | — | IFRS taxonomy commercial use needs a paid licence; must not be bundled without one |
| SEC EDGAR APIs | 2024-06 documentation set | `data.sec.gov` companyfacts/submissions ingestion with declared User-Agent and bounded transport | `implements` (client) | `src/atlas/ingestion`, `tests/test_sec_transport_limits.py` | no fair-access rate governor (10 req/s), no conditional requests/ETag caching, no nightly bulk-snapshot vetting |
| SEC bulk data sets (Financial Statement, Notes, 13F, N-PORT, N-CEN, insider) | quarterly/monthly, current | registered as datasets with rights metadata in the open-data registry (PR #1); no bulk bytes stored | `uses` | `data/open_data/registry.json` | no published release, no independent restore, no as-filed vs extracted reconciliation |

## 2. Entity and reference data

| Standard | Edition | What Atlas does | Level | Evidence | Gap |
| --- | --- | --- | --- | --- | --- |
| CIK | SEC 10-digit zero-padded | primary issuer identity in IDs and queries | `uses` | `ISS-CIK0000320193` identifier form; `src/atlas/core/ids.py` | none material |
| LEI | GLEIF LEI 3.1 (golden copy, 3×/day) | GLEIF is a registered open-data dataset only; no LEI field on issuer records | `absent` | `src/atlas/open_data/adapters.py` (generic JSON adapter) | needs an LEI field, a CIK↔LEI mapping with provenance and confidence, and dispute handling — **no official SEC↔GLEIF crosswalk exists** |
| ISO 4217 (currency) | ISO 4217:2015; code lists free from SIX | currency held as an uppercased string on units and evidence rows; mixed-currency arithmetic is refused | `uses` | `src/atlas/core/units.py` (`currency`), `CurrencyMismatch` error | codes are not checked against the ISO list; no minor-unit or historical-currency handling (e.g. retired codes) |
| ISO 10383 (MIC) | ISO 10383:2012; MIC list published by SWIFT | `mic` is a text attribute of bars and venues; `XNAS` used in fixtures | `uses` | `src/atlas/learning/data.py`, `bar.mic` column | no validation against the published MIC file, no operating/exchange MIC distinction, no segment MIC |
| ISO 8601 (date/time) | ISO 8601-1:2019, -2:2019 | timestamps normalised to `YYYY-MM-DDTHH:MM:SSZ`; dates as `YYYY-MM-DD`; parsing accepts offset forms | `implements` (profile subset) | `src/atlas/core/temporal.py` (`_DT_FMT`, `to_utc`) | this is a fixed profile, not the whole standard; no interval/duration/recurring-interval support; the standard text is not redistributed |

## 3. Interoperability standards

| Standard | Edition | What Atlas does | Level | Evidence | Gap |
| --- | --- | --- | --- | --- | --- |
| OpenAPI | 3.1.0 (spec 3.1.2, 2025-09-19) | FastAPI publishes a 3.1.0 document: **157 paths / 172 operations**, verified at this commit | `implements` | `atlas.terminal.api:create_app(...).openapi()` | no contract tests against the published document beyond the API tests; no documented versioning policy for breaking changes |
| Model Context Protocol | current 2026-07-28; Atlas supports 2024-11-05 and 2025-06-18 | JSON-RPC server with tool surface, per-call deadline, read-only columnar tools | `implements` (older revisions) | `src/atlas/mcp/protocol.py` (`PROTOCOL_VERSION = "2024-11-05"`, `SUPPORTED_PROTOCOL_VERSIONS`) | the 2026-07-28 revision removed protocol-level sessions and `Mcp-Session-Id` and moved version negotiation into `_meta`; Atlas has not implemented it |
| FINOS FDC3 | 2.2 (adopted 2025-04-01) | nothing | `absent` | — | an FDC3 *app* claim needs a Desktop Agent connection; an honest first step is emitting `fdc3.instrument`/`fdc3.organization` context JSON |
| W3C PROV | PROV-DM/O/N Recommendations 2013-04-30 | internal relational provenance only (`evidence`, `evidence_supersession`, `computation`, `model_run`) | `absent` (as a standard) | `src/atlas/storage/migrations.py` | no PROV-O/PROV-JSON export; mapping decisions needed (see §4) |
| SPDX / CycloneDX SBOM | SPDX 2.3 identifiers in metadata; CycloneDX-style SBOM generated | `scripts/release_manifest.py` emits an SBOM; wheel metadata declares `License-Expression` | `implements` (partial) | `artifacts/release/`, `scripts/release_manifest.py` | SBOM is "CycloneDX-style", not schema-validated against a CycloneDX version |

## 4. Mapping notes that will decide the integration work

**PROV mapping for the evidence ledger.** Entities are immutable content versions (`evidence`
rows carry `content_hash`), Activities are ingestion/computation/model runs, Agents are sources
and operators. A new revision must be a new Entity plus `wasRevisionOf`, not `alternateOf`;
`wasGeneratedBy` links an entity to the run that produced it; `used` links a run to its inputs.
A hash demonstrates byte identity only — it is not an authorship or truth claim, and no signature
exists in Atlas.

**FDC3 mapping is smaller than it looks.** `fdc3.instrument` requires an `id` block that can carry
FIGI/ISIN/CUSIP/ticker; Atlas has ticker and MIC, and no FIGI/ISIN. Emitting context would
therefore be partially populated and must say so, rather than emitting a fabricated ISIN.

**XBRL validation is an external dependency, not a sprint.** Arelle is Apache-2.0 and is the
certified validating processor; DQC rules are XBRL US's and run as a Xule plugin with
regime-specific rule sets and effective dates. Claiming "XBRL validated" without running a
validation process would violate the claim levels above.

## 5. Statements Atlas may and may not make

May say:

* "consumes SEC XBRL facts from the EDGAR JSON APIs, retaining taxonomy, tag, unit and accession"
* "emits OpenAPI 3.1.0 describing 157 paths"
* "implements MCP revisions 2024-11-05 and 2025-06-18"
* "uses ISO 8601-formatted UTC timestamps, ISO 4217 currency codes and ISO 10383 MIC strings"

May not say (yet):

* "XBRL compliant", "iXBRL capable", "GAAP/IFRS taxonomy conformant"
* "FDC3 compliant", "FDC3 app", "FDC3 platform"
* "PROV compliant"
* "MCP 2026-07-28 compatible"
* "validated ISO 4217/10383 codes" — the codes are carried, not validated
