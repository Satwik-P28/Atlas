# Research memo format

Contract: `atlas.research_memo.v1` (`src/atlas/research/memo.py`). Persisted as a
`research_object` of kind `memo` using the existing versioned store.

## One object, several views

The memo is authoritative. Markdown, HTML and JSON are renders of the same claim register, so
a screen, a downloaded report and a machine-readable manifest cannot disagree about a number.
No export format recomputes a value.

## Object layout

| Field | Content |
| --- | --- |
| `schema`, `memo_version` | `atlas.research_memo.v1`, `1.0.0`. |
| `memo_id` | `RMO-` + first 16 hex of the content hash. Derived. |
| `name` | Human name; the saved research object uses it. |
| `workspace_id` | The research workspace the memo was created from, or `null`. |
| `issuer` | Issuer id, legal name, CIK, SIC, ticker, business model, valuation method. |
| `cutoff`, `mode` | Information cutoff and availability mode. |
| `objective` | The research question, stated once. |
| `claims` | The verified claim register (see the claim contract). |
| `sections` | 20 ordered sections, each with claim ids, items and notes. |
| `integrity` | Four independent dimensions, failures and outcome counts. |
| `citations` | Resolved evidence citations, the market pin, and model citations. |
| `rights` | Redistributability decision and blocked sources. |
| `manifest` | Evidence dependencies, observation pins, model fingerprints, assumptions. |
| `content_hash` | SHA-256 over everything except derived fields. |

## Content hash

`memo_hash()` hashes a canonical JSON encoding after removing `content_hash`, `generated_at`,
`memo_id`, each claim's `research_object_id`, and the manifest's own `content_hash`. Those are
derived, so the hash is stable across a rebuild and can be recomputed by a reviewer from the
published document.

## Sections

Identity and version · issuer and security · information cutoff · research objective ·
financial summary · historical analysis · valuation methodology · model assumptions ·
scenarios and sensitivity · numerical validation · market comparison · analyst thesis ·
risks and counterarguments · evidence coverage · unresolved contradictions · source
limitations · research integrity · references · reproduction manifest · export and rights.

Every section is generated from the shared register. There is no second calculation path for
"sections seen on screen" versus "sections in the download".

## Exports

| Format | Media type | Notes |
| --- | --- | --- |
| `markdown` | `text/markdown` | Tables and claim register; deterministic, byte-stable. |
| `html` | `text/html` | Self-contained with inline CSS; every dynamic value escaped with `html.escape(..., quote=True)`. |
| `pdf` | `application/pdf` | Deterministic in-repo PDF renderer; bytes are covered by the byte digest. |
| `json` | `application/json` | The manifest plus the full memo, sorted keys. |

Each export carries a manifest with the format, the SHA-256 of the exported bytes, the memo
content hash, the object id and version, the evidence dependencies, the observation pins, the
model fingerprints, the integrity outcomes and the rights decision.
`verify_export()` recomputes the digest and reports `content_hash_matches`, so a tampered
manifest is detectable. Every export manifest's `memo_content_hash` is mandatory: a missing
or malformed value raises `IntegrityViolation` unconditionally, regardless of whether
`schema` or `format` is present.

The standalone memo-hash guarantee is narrower for rendered formats:

* **JSON:** `verify_export()` recomputes `memo_hash()` from the exported memo and requires
  both `manifest.memo_content_hash` and the exported memo's `content_hash` to match it. A
  mismatch raises `IntegrityViolation`. JSON is the only export that claims independent
  memo-hash verification; the result sets `memo_hash_verified: true`.
* **Markdown, HTML and PDF:** the canonical memo hash cannot be recomputed from the rendered
  text or bytes. `verify_export()` still requires a well-formed declared memo hash and checks
  the byte digest, but it does **not** treat the hash text appearing in the content as
  verification. It reports `memo_hash_verified: false` and `memo_hash_verifiable: false`.
  Export build verifies the stored memo's declared hash before rendering and writes that
  verified hash into the manifest. These formats do not claim standalone memo-hash
  verification.

For stored memos, the top-level `content_hash` is mandatory and is verified on load, save and
export build. If the memo's own `manifest.content_hash` is present it must equal the
declared `content_hash`; a mismatch raises `IntegrityViolation` (the field is optional and
is excluded from the canonical hash). A matching hash establishes content consistency, not
cryptographic authenticity or authorship.

## Escaping and safety

Source text and analyst text are escaped in HTML; no template evaluates content. A `<script>`
in a company name renders as text. The export refuses to run when a cited source is not
redistributable, so a restricted vendor series cannot be embedded in a distributable report.

## Versioning

`ResearchMemoService.save()` writes an immutable `research_object` version. Editing produces a
**new** version; the old one stays retrievable and reproducible. `compare()` reports added
claims, removed claims and changed claims (value, statement, evidence), plus assumption and
model-fingerprint differences. Nothing overwrites the old memo because a filing or a provider
revision exists.

## Determinism

The memo excludes wall-clock timestamps from its hash, drops runtime timings from the model
audit before packaging, and sorts every id list. Two builds of the same issuer at the same
cutoff and assumptions produce the same `content_hash`.
