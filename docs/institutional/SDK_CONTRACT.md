# SDK contract (Phase 11.3, Stage 7)

The SDK is a **narrow, versioned façade over the evidence kernel**, not a second implementation. This
document is the contract: the operations, the response shapes, the error behaviour and what is
deliberately absent. It is written against the API that already exists and is exercised by
`examples/stock_research_integration/demo.py`.

> **Status.** The contract and a working reference integration exist and were executed
> (`artifacts/phase11_2/integration_demo.json`: as-reported 100,000,000 → restated 92,000,000, CLI
> cutoff 100,000,000, certificate `SOURCE_VERIFIED` 67/67, 17 MCP tools). A packaged `atlas.sdk`
> module was **not** added in this phase: the environment lost command execution before it could be
> written, run and tested, and shipping an unexecuted wrapper would violate the rule that a module is
> not a feature until it has run. It is recorded as an open item with this contract as its spec.

## Scope

| Operation | Backed by | Returns |
| --- | --- | --- |
| issuer lookup | `SecurityMaster`, `read_models` | issuer id, CIK, legal name, ticker |
| financial statements, as of a date | `EvidenceKernel.as_of` | facts grouped by statement line |
| as-reported value | `as_of` at the pre-restatement instant | value + accession + availability |
| restated value | `as_of` after the amendment | value + accession + revision kind |
| revision history | `EvidenceKernel.history` | ordered revisions with accession and timestamps |
| source provenance | `EvidenceKernel.provenance` | record, source, raw document, revision chain |
| financial calculations | `atlas.fec.valuation`, `atlas.finance.*` | values with an audit block |
| certificate verification | `atlas.cli verify-certificate` | status, level, checks, recomputed value |

Not in scope: retrieval over filing text, screening across a universe, portfolio construction,
price data, persistence of client objects.

## Response envelope

Every response is a dict with a versioned schema and the evidence it came from:

```json
{
  "schema": "atlas.sdk.facts.v1",
  "as_of": "2024-06-03T00:00:00Z",
  "mode": "public_available",
  "issuer": {"issuer_id": "ISS-CIK0009999901", "cik": "0009999901"},
  "facts": [
    {"concept": "revenue", "value": "100000000", "unit": "USD",
     "period": {"start": "2024-01-01", "end": "2024-03-31"},
     "accession_number": "0009999901-24-000004", "form_type": "10-Q",
     "availability_time": "2024-05-01T16:05:12Z", "revision_kind": "original",
     "evidence_id": "EV-fe5ae56918bc572c901f67f9"}
  ],
  "excluded_not_yet_available": 0,
  "notes": []
}
```

Rules that are part of the contract, not conventions:

1. **Values are strings.** A float cannot represent a reported figure exactly, and a consumer that
   rounds silently is a consumer that reports a different number.
2. **Every fact carries `evidence_id` and `accession_number`.** A fact without provenance is not
   returned.
3. **`excluded_not_yet_available` is always present.** A point-in-time answer that hides how much it
   excluded is indistinguishable from a leaky one.
4. **`as_of` is required.** There is no "latest" default, because the latest is the answer that
   changes under you.
5. **`mode` is explicit** (`public_available` or `atlas_ingested`), and the two are never mixed in one
   response.

## Error behaviour

| Code | When | Caller should |
| --- | --- | --- |
| `unknown_issuer` | no issuer matches the identifier | ask for a CIK |
| `no_data_at_cutoff` | the issuer exists but nothing was available by that instant | widen the cutoff or check the corpus |
| `ambiguous_identifier` | a name matches more than one registrant | supply a CIK |
| `unsupported_concept` | the concept is one of `UNSUPPORTED_FAMILIES` or unmapped | read `reason`; do not substitute |
| `model_rejected` | valuation inputs failed validation (g ≥ WACC, no share count) | fix the input; the error names the field |
| `certificate_invalid` | verification failed | read `problems` |

Errors are raised as exceptions carrying `code` and `reason`; a partial response is never returned in
place of an error, and an empty list is never used to mean "could not".

## Versioning

- `schema` strings are versioned in the payload (`atlas.sdk.facts.v1`), so a consumer can pin.
- Additive fields do not bump the version; removing or redefining a field does.
- The kernel's Python API is not stable across minor releases; the façade is.

## Reference integration

`examples/stock_research_integration/demo.py` is the working example: it builds a synthetic store,
asks for the same fact on two dates, prints the CLI cutoff, calls provenance, verifies the repository
certificate and opens an MCP session. It is deliberately a screener-shaped consumer: read a fact,
carry its provenance, show the revision when one exists.

```bash
python examples/stock_research_integration/demo.py
```

Output (from the executed run):

```
as reported  (2024-06-03T00:00:00Z): 100,000,000 USD from 0009999901-24-000004
after restating (2024-09-03T00:00:00Z): 92,000,000 USD from 0009999901-24-000031
CLI cutoff   : 100000000
certificate  : valid
MCP tools    : 17
```

## Constraints the SDK keeps

- No unauthenticated remote service is introduced. The SDK is a local library; the MCP server binds
  to stdio.
- No dependency on the terminal or the web UI: `atlas.storage.db` plus `atlas.evidence.kernel` is
  enough, and the optional extras are only needed for their own features.
- No model is run on the caller's behalf: calculations are explicit calls with explicit inputs.
