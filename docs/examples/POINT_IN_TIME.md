# Point-in-time retrieval, demonstrated

Most financial datasets answer "what is the revenue for Q1 2024?" with the newest number on disk.
That answer is a look-ahead: on 2024-06-03 nobody knew the amended figure. Atlas answers the
question as of the instant you name, and says which filing each number came from.

This example is generated from real command output by
`experiments/phase11_1/point_in_time_demo.py`. The source of the block below is
`artifacts/phase11_1/point_in_time_readme_snippet.md`, which the script writes from the CLI
response rather than from a template.

## The demonstration

Two filings report the same quarter. The original `10-Q` says 100,000,000 USD; a later `10-Q/A`
says 92,000,000 USD. The later record carries an **explicit target link** (`supersedes`) to the
original assertion, so the revision is evidenced rather than inferred from chronology or the `/A`
suffix.

```console
$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-06-03 --concept revenue
value=100000000 unit=USD
  evidence_id=EV-fe5ae56918bc572c901f67f9
  accession_number=0009999901-24-000004 (10-Q)
  availability_time=2024-05-01T16:05:12Z
  excluded_not_yet_available=1

$ atlas --db demo.db --json asof --cik 0009999901 --date 2024-09-03 --concept revenue
value=92000000 unit=USD
  evidence_id=EV-ed9f0edc6d7f58189589d332
  accession_number=0009999901-24-000031 (10-Q/A)
  availability_time=2024-08-14T16:02:00Z
  revision_kind=restatement revision_count=2
```

| Query date | Value reported | Evidence | Filing |
| --- | --- | --- | --- |
| `2024-06-03T00:00:00Z` (before the amendment) | 100,000,000 USD | `EV-fe5ae56918bc572c901f67f9` | 10-Q `0009999901-24-000004` |
| `2024-09-03T00:00:00Z` (after the amendment) | 92,000,000 USD | `EV-ed9f0edc6d7f58189589d332` | 10-Q/A `0009999901-24-000031` |

## What the output is telling you

**Nothing was overwritten.** Both rows describe `2024-01-01..2024-03-31`. The difference is when each
became knowable: the original at `2024-05-01T16:05:12Z`, the amendment at `2024-08-14T16:02:00Z`.
The amendment is recorded as revision 2 of the lineage and names the fact it superseded through the
explicit target link (`EV-fe5ae56918bc572c901f67f9`); the original keeps its own identifier forever,
so a citation made in June still resolves in September. Under selection policy
`atlas.select.point_in_time.v3`, the result also exposes the applied edge in `supersessions` and
both values in `superseded_assertions`.

**Without that explicit link the later filing would not supersede.** A `10-Q/A` with a different
value and no recorded target link is filing-level evidence only. Selection would report
`reason_code="conflicting"` with `conflict_kind="unresolved_revision"`, list both candidates with
their accessions and dates, and return no selected value.

**Availability is explicit and separate from the period.** `availability_time` is a first-class field,
not a filter applied at query time by convention. `availability_basis=synthetic.demo` says how that
instant was established; `availability_precision=exact` says it is not a modelled bound. When Atlas
has to model a release instant it labels the value as a bound instead of inventing a timestamp.

**Excluded evidence is reported, not hidden.** The first query returns
`excluded_not_yet_available=1`: one record existed in the database that was not available at the
requested instant. A caller can therefore distinguish "no such fact" from "a fact exists but was not
knowable yet" — which is exactly the difference between an empty result and a look-ahead.

**`revision_kind` and `revision_count` are part of the answer.** `original`, revision 1, then
`restatement`, revision 2, plus a `multiple_versions` quality flag on the later row. A consumer that
wants "as originally reported" asks for the earlier instant; a consumer that wants the evidenced
revision asks for the later one and can inspect both values through `superseded_assertions` and
`supersessions`. Neither request has to know the accession number in advance, and a claim of
supersession without an explicit target link is refused rather than guessed.

## Running it

```console
$ python experiments/phase11_1/point_in_time_demo.py
```

The script builds `artifacts/phase11_1/point_in_time.db`, ingests both filings through the real
evidence kernel, runs the queries above **through the CLI** (subprocess, parsed output, exit code
checked), verifies that the two dates return different evidence identifiers, and writes
`artifacts/phase11_1/point_in_time.json` plus the snippet file. It exits non-zero if either query
returns the wrong evidence id or if the superseded fact is not reported.

Fixture properties:

| Item | Value |
| --- | --- |
| Issuer | `ISS-CIK0009999901`, ticker label `ATLS-DEMO` |
| Concept | `revenue`, unit `USD` |
| Period | `2024-01-01..2024-03-31`, fiscal `Q1` |
| Filings | `0009999901-24-000004` (10-Q), `0009999901-24-000031` (10-Q/A) |
| Numbers | invented (synthetic); no third-party data |
| Licence | Apache-2.0, the repository licence |

The accession URLs point at `https://example.invalid/atlas-demo/…` on purpose: this is a synthetic
fixture, and a plausible-looking SEC URL would invite the reader to believe the numbers are real.

## Doing it on real filings

```console
$ export ATLAS_SEC_USER_AGENT='YourApp/1.0 you@example.com'
$ atlas --db var/atlas.db init
$ atlas sec sync --cik 0000320193
$ atlas --db var/atlas.db --json asof --cik 0000320193 --date 2026-09-30 --concept revenue
```

`--db` and `--json` are global options and must precede the subcommand. `--date` accepts a date or a
timestamp; a bare date means midnight UTC. The same selection is available programmatically through
`atlas.evidence.kernel`, and through the MCP tool `get_company_financials` with an `as_of` argument.

## What this example does not prove

- It does not prove that the availability instant of a real filing is correct: the fixture declares
  it, and real ingestion derives it from EDGAR acceptance time plus a publication rule, labelled
  `availability_is_estimated` where modelled.
- It does not prove the restatement is the economically correct reading. It proves that Atlas keeps
  both records addressable and reports which one it returned.
- It does not prove that a form `/A` alone establishes a restatement: the fixture's explicit target
  link is what supports the supersession, and an unlinked `/A` disagreement is a conflict.
- Two filings and one concept are not a restatement corpus. Chains longer than two, reclassifications
  without an amendment, and same-day amendments are not exercised by this example.
