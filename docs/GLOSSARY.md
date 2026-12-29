# Glossary of financial evidence concepts

This glossary defines the evidence-level terms Atlas uses when it traces a number to a
filing. Each entry states a definition, explains why it matters, and gives a **synthetic**
example drawn from the repository's own demo fixtures (invented numbers, no third-party
data). Definitions are kept consistent with
[`CONCEPTS.md`](CONCEPTS.md), [`RESEARCH_INTELLIGENCE.md`](RESEARCH_INTELLIGENCE.md),
[`docs/examples/POINT_IN_TIME.md`](examples/POINT_IN_TIME.md) and
[`docs/examples/CERTIFICATE_WALKTHROUGH.md`](examples/CERTIFICATE_WALKTHROUGH.md).

For the closed registry of 32 canonical concepts, see [`CONCEPTS.md`](CONCEPTS.md).

## Quick reference

| Term | One-line definition |
| --- | --- |
| Accession number | The SEC identifier of one filing submission (e.g. `0000320193-23-000106`). |
| Fiscal period | The period a fact *describes* (`fy`/`fp`, start/end, duration vs instant). |
| Statement scope | Which statement family / consolidation level a cell belongs to (consolidated vs segment, statement vs note). |
| Currency | The monetary unit a value is reported in; never converted or combined. |
| Scale | The power-of-ten multiplier printed on a statement (e.g. "in millions" = 10^6). |
| Restatement | A later filing reporting a different value for the same period; both records are kept. |
| Certificate verification | Independent re-check of an answer certificate against pinned source bytes and arithmetic. |

## Accession number

**Definition.** The accession number is the identifier the SEC assigns to a single filing
submission. It has the form `CIK-YY-NNNNNN` (for example `0000320193-23-000106`) and
appears with a form type such as `10-K` or `10-Q`. An amended filing carries an `/A`
suffix on the form type (`10-Q/A`) and its own accession number.

**Why it matters.** Atlas stores the accession number on every fact, so a number can be
traced to the exact submission that reported it. Two accessions can describe the same
period (original and amendment); the accession is what distinguishes them.

**Synthetic example.** From `docs/examples/POINT_IN_TIME.md`:

```text
$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-06-03 --concept revenue
value=100000000 unit=USD
  evidence_id=EV-fe5ae56918bc572c901f67f9
  accession_number=0009999901-24-000004 (10-Q)
  availability_time=2024-05-01T16:05:12Z

$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-09-03 --concept revenue
value=92000000 unit=USD
  evidence_id=EV-ed9f0edc6d7f58189589d332
  accession_number=0009999901-24-000031 (10-Q/A)
  availability_time=2024-08-14T16:02:00Z
```

The two accessions `0009999901-24-000004` (10-Q) and `0009999901-24-000031`
(10-Q/A) both describe `2024-01-01..2024-03-31`; the accession is what tells you which
submission each value came from.

**See also:** restatement, availability.

## Fiscal period

**Definition.** The fiscal period is the window a fact *describes*, as opposed to when it
became public. Atlas records it as `fiscal_year` (e.g. `2023`), `fiscal_period`
(`FY`, `Q1`, `Q2`, …), `period_type` (`duration` for flows such as revenue, `instant`
for stocks such as assets) and `period_start`/`period_end`. A company's fiscal year end
need not match the calendar year (Apple's is `0928`).

**Why it matters.** Availability and fiscal period are independent. A 10-K filed in
November 2023 describes a fiscal year that ended in September 2023. Queries filter by
availability, not by fiscal period, so a historical query returns the value that was
knowable at the cutoff even if the fiscal period is long past.

**Synthetic example.** A duration fact for revenue:

```json
{
  "concept": "revenue", "value": "383285000000", "unit": "USD", "currency": "USD",
  "period_start": "2022-09-25", "period_end": "2023-09-30",
  "period_type": "duration", "fiscal_year": 2023, "fiscal_period": "FY"
}
```

and an instant fact for assets on the same filing:

```json
{ "concept": "assets", "period_end": "2023-09-30", "period_type": "instant",
  "fiscal_year": 2023, "fiscal_period": "FY" }
```

**See also:** `docs/TERMINAL_CONTRACT.md` §2.2, `docs/VALIDATION.md` (period checks).

## Statement scope

**Definition.** Statement scope is the consolidation level and statement family a cell
belongs to: consolidated group vs a segment, and statement vs note. When a table prints
several scopes side by side, Atlas requires an explicit "Consolidated" column-group
label and selects only that group; cells are tagged `scope = consolidated`.

**Why it matters.** Mixing a consolidated figure with a segment figure, or a note with a
statement, would produce a meaningless result. Atlas refuses rather than guess:

- `scope_mismatch` — operands come from incompatible statement scopes.
- `mixed_reporting_scope` — consolidated and segment figures would be combined.

Statement identity itself comes from titles, section headings and table shape; a note
can never outrank a statement, and an untitled table is admitted only with
corroborating structure.

**Synthetic example.** A filing table prints two column groups side by side:

| Row label | Consolidated 2023 | Segment A 2023 |
| --- | --- | --- |
| Revenue | 100,000,000 | 25,000,000 |
| Operating income | 30,000,000 | 8,000,000 |

Atlas selects only the "Consolidated" group, so a revenue question returns
`100,000,000` with `scope = consolidated`. Asking for a ratio that mixes the
consolidated revenue with the segment operating income is refused with
`mixed_reporting_scope`.

**See also:** `docs/RESEARCH_INTELLIGENCE.md` §"Statement and scope identity".

## Currency

**Definition.** Currency is the monetary unit a value is reported in (`USD`, `EUR`, …).
Atlas treats a different currency as a **separate fact**: currencies are never
converted or combined, and ratios are computed only from same-currency inputs.

**Why it matters.** Mixing EUR and USD revenue into one total would be wrong; Atlas
keeps them apart and reports them separately. Reconciliation compares currencies as
reported, by design.

**Synthetic example.** Two observations for the same concept and period but different
currencies are stored as two distinct facts:

```text
concept=revenue  value=100000000  unit=USD  currency=USD  accession=… (10-K)
concept=revenue  value= 92000000  unit=EUR  currency=EUR  accession=… (10-K)
```

A query for revenue returns both, labelled by currency; there is no implicit conversion.
Derived metrics refuse incompatible inputs with a typed missing result (`status="missing"`,
`reason_code="unit_mismatch"`, and an exact `mismatch_kind`); a concept with multiple
incompatible facts for one period is reported as `ambiguous` with visible candidates.
Note the known limitation that the symbol `$` is read as USD, so a filing using `$`
for a non-USD dollar would be misread.

**See also:** `docs/CONCEPTS.md` policy 4, `docs/REPORT.md` (multi-currency).

## Scale

**Definition.** Scale is the power-of-ten multiplier printed on a statement (e.g.
"amounts in millions" means scale 10^6). A printed figure of `34,229` at scale 6 is
`34,229,000,000`. Atlas carries scale on the pinned source cell, and verification
recomputes from the printed (scaled) value.

**Why it matters.** Dropping or misreading the scale changes a number by orders of
magnitude. The manifest pins `scale` alongside the cell coordinates and raw text so the
verifier can reproduce the result independently.

**Synthetic example.** From `docs/examples/CERTIFICATE_WALKTHROUGH.md`: a synthetic
10-K reports net sales of `34,229` in millions for 2022.

```text
printed cell text: "34,229"
scale:            6   (10^6)
parsed value:     34,229,000,000 USD
```

The manifest pins `scale = 6` and the raw text `34,229`; the verifier recomputes
`34229.00` (in millions) and compares it to the claimed answer.

**See also:** `docs/examples/CERTIFICATE_WALKTHROUGH.md`.

## Restatement

**Definition.** An evidenced restatement or amendment is a later filing that reports a
different value for the same concept and period as an earlier filing **and** carries an
explicit revision relation and target link to that earlier assertion (`record.supersedes`
or `filing.amends_accession`). Atlas does **not** overwrite the original: it keeps both
records and retains the predecessor in `superseded_assertions`/`supersessions`. A later
filing with a different value but no evidenced target link is a **conflict**, not a
restatement: both values remain candidates, `selected` is null, and form `/A` alone is
filing-level evidence only.

**Why it matters.** A citation made in June must still resolve in September. By keeping
both records addressable, Atlas can answer "as originally reported" (query the earlier
instant) or show the evidenced revision and its predecessor (after the later instant)
without knowing the accession number in advance; an unlinked disagreement is refused
instead of silently choosing one value.

**Synthetic example.** From `docs/examples/POINT_IN_TIME.md`, where the later record
explicitly targets the original (`supersedes` / `amends_accession`):

```mermaid
flowchart LR
  O["Original 10-Q\n100,000,000 USD\naccession 0009999901-24-000004\navailable 2024-05-01T16:05:12Z\nrevision_kind = original"]
  A["Amendment 10-Q/A\n92,000,000 USD\naccession 0009999901-24-000031\navailable 2024-08-14T16:02:00Z\nrevision_kind = restatement, explicit target link, count = 2"]
  O -->|explicit target link| A
  Q1["Query as of 2024-06-03"] --> O
  Q2["Query as of 2024-09-03"] --> A
```

Both rows describe `2024-01-01..2024-03-31`. The first query returns
`excluded_not_yet_available = 1` to signal that a record existed but was not yet
knowable. Without the explicit target link the same `/A` form would create no edge: the
later query would report a `conflicting`/`unresolved_revision` conflict with both
candidates and no selected value.

**See also:** accession number, availability, `docs/USER_GUIDE.md`.

## Certificate verification

**Definition.** Certificate verification is the independent re-check of an answer
certificate against a pinned source manifest and archived document bytes, plus an
exact-arithmetic reimplementation of the calculation. It produces a level, not just a
pass/fail:

- `ARITHMETIC_VERIFIED` — the certificate is internally consistent: fingerprint
  matches, requirement and computation agree on operator/concept/period/answer type,
  declared concepts match bound inputs, and an independent exact-fraction
  reimplementation reproduces the result. No source was checked.
- `SOURCE_VERIFIED` — everything above, plus the snapshot bytes hash to the manifest's
  `document_sha256`, the cited table/cell exist, the printed cell text matches, issuer
  identity agrees, and the arithmetic from the printed value matches the claim.
- `SOURCE_UNVERIFIED` — source could not be checked (lower level, not a failure by
  default).
- `INVALID` — a check failed (tampered value, altered bytes, …).

`--strict` makes a non-checkable source a failure rather than a lower level, and
refuses certificates with no document digest at all.

**Why it matters.** A fingerprint proves a document is the one that was signed; it
proves nothing about whether it agrees with a filing. The verifier therefore recomputes
the result from the bound source cell instead of trusting a hash. Even
`SOURCE_VERIFIED` does not prove the filing's publication time, that the resolved
concept is the economically intended reading, or that an unsigned manifest was authored
honestly.

**Synthetic example.** From `docs/examples/CERTIFICATE_WALKTHROUGH.md`, four runs over
one synthetic certificate (net sales `34,229` in millions, 2022):

```mermaid
flowchart TD
  C["Certificate (net sales 34,229, scale 6)"]
  C --> A["1. Arithmetic only\n--json verify-certificate\ncert.json\nexit 0 · ARITHMETIC_VERIFIED"]
  C --> S["2. + manifest + snapshots --strict\nexit 0 · SOURCE_VERIFIED"]
  C --> T["3. Tampered value, re-signed\ncert.tampered.json\nexit 1 · INVALID\nindependent_arithmetic mismatch"]
  C --> B["4. Altered source bytes\nsnapshots_altered\nexit 1 · INVALID\nsource_bytes_sha256 mismatch"]
```

| Failure mode | Caught by |
| --- | --- |
| internally inconsistent certificate | fingerprint and agreement checks |
| self-consistent but unevidenced claim | level stays `ARITHMETIC_VERIFIED` |
| edited claim with valid signature | independent arithmetic from the bound cell |
| edited source document | document digest pinned by the manifest |
| wrong concept or period | nothing automatic — stated as a limitation |

**See also:** `docs/examples/CERTIFICATE_WALKTHROUGH.md`,
`docs/RESEARCH_INTELLIGENCE.md` §"Verification and refusal".

---

*Last updated to match repository state at v0.3.0-beta.2 (experimental beta, target release). Synthetic examples use
invented data only; see each cited example for licence and fixture details.*
