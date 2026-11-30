# XBRL validation: what was measured on 30 real filings

This document replaces the sentence "Atlas consumes XBRL" with a measurement, a method, and a list
of what the measurement does not establish. It is the evidence behind the XBRL and Inline XBRL rows
of the [standards matrix](STANDARDS_MATRIX.md).

## 1. Why this was run

Atlas ingests SEC `companyfacts` JSON. That JSON is a derived projection: the SEC has already
resolved the document, chosen contexts and dropped what it does not publish. Three questions cannot
be answered from it and were being answered implicitly:

1. How much of a filing is **dimensional** (segment, product, geography, class of stock) rather than
   consolidated? A system that cannot answer this cannot justify treating a number as "the"
   consolidated number.
2. Do issuers report **contradictory values** for the same concept in the same context? If they do,
   any resolver that silently picks one is unsound.
3. Do these documents **validate**? If Atlas claims to handle XBRL, the claim has to be checked by a
   validating processor rather than by Atlas's own parser agreeing with itself.

## 2. Method

| Item | Value |
| --- | --- |
| Reference implementation | Arelle 2.47.5 (`arelle-release`), the Apache-2.0 validating processor |
| Corpus | 30 issuers, 8 sectors, the most recent 10-K available for each on 2026-11-29 |
| Documents | 30 primary iXBRL documents, 248,387,611 bytes total, fetched from EDGAR into a temporary cache |
| Parse time | 98.49 s total; 0.12 s minimum, 8.38 s maximum per issuer |
| Implementation | `experiments/phase11_1/xbrl_corpus.py` |
| Raw results | `artifacts/phase11_1/xbrl_corpus.json` |

Each document is loaded as a model and then inspected. Definitions matter more than the counts, so:

- **fact** — a reported XBRL fact in the instance, after Arelle's own inline-transformation handling.
  Nil facts are counted separately and excluded from value comparisons.
- **context** — a reported context. A context is **dimensional** if it carries an explicit or typed
  member (segment, geography, class of stock, product); otherwise it is **consolidated**.
- **contradictory fact group** — same concept, same context, same unit, more than one distinct
  reported value. These are not restatements across filings; they are disagreements *inside one
  document*.
- **extension namespace** — a namespace declared by the filing that is not the US-GAAP, DEI, country
  or executive-compensation standard namespace. The issuer's own namespace is an extension.
- **validation message** — a message from Arelle's validation pass with a non-empty message. Arelle
  records 1,272 empty-message entries per document in this version (`model.errors`); counting those
  as errors would have produced a spectacular and false failure rate, so they are filtered out
  explicitly.
- **calculation inconsistency** — Arelle's own calculation-linkbase check (a reported total that does
  not equal the sum of its reported children within the declared decimals).

Rights: SEC EDGAR filings are U.S. federal government works. Documents are fetched to a temporary
cache and only derived measurements are recorded; no filing bytes are committed to this repository.

## 3. Results

Aggregate over 30 documents:

| Measure | Value |
| --- | --- |
| Facts | 146,267 |
| Contexts | 42,401 |
| Consolidated facts | 33,728 (23.1%) |
| Dimensional facts | 112,485 (**76.9%**) |
| Nil facts | 236 |
| Contradictory fact groups | 218 |
| Extension facts | 23,514 |
| Distinct extension namespaces | 88 |
| Calculation inconsistencies | **0** |
| Validation messages | **0** |
| Facts declaring a different entity identifier than the document's registrant | 0 |

Per issuer:

| Ticker | Sector | CIK | Facts | Consolidated | Dimensional | Contexts | Nil | Contradictory groups | Extension facts | Validation msg |
|---|---|---|---|---|---|---|---|---|---|---|
| AAPL | technology | 0000320193 | 1,242 | 729 | 513 | 181 | 2 | 2 | 113 | 0 |
| MSFT | technology | 0000789019 | 1,869 | 903 | 966 | 446 | 2 | 6 | 163 | 0 |
| NVDA | technology | 0001045810 | 1,305 | 803 | 502 | 281 | 0 | 11 | 102 | 0 |
| ORCL | technology | 0001341439 | 2,195 | 1,040 | 1,155 | 545 | 2 | 12 | 224 | 0 |
| JPM | banking | 0000019617 | 8,442 | 1,833 | 6,609 | 2,216 | 2 | 23 | 1,747 | 0 |
| BAC | banking | 0000070858 | 8,262 | 1,494 | 6,768 | 2,393 | 8 | 43 | 1,495 | 0 |
| WFC | banking | 0000072971 | 54 | 0 | 0 | 0 | 0 | 2 | 5 | 0 |
| C | banking | 0000831001 | 10,071 | 1,802 | 8,269 | 3,030 | 1 | 16 | 2,213 | 0 |
| AIG | insurance | 0000005272 | 6,994 | 1,544 | 5,450 | 2,017 | 2 | 3 | 881 | 0 |
| MET | insurance | 0001099219 | 9,863 | 1,833 | 8,030 | 3,109 | 2 | 7 | 889 | 0 |
| PRU | insurance | 0001137774 | 10,999 | 1,647 | 9,352 | 3,852 | 2 | 3 | 1,697 | 0 |
| ALL | insurance | 0000899051 | 5,280 | 1,420 | 3,860 | 1,386 | 27 | 9 | 1,078 | 0 |
| CAT | manufacturing | 0000018230 | 3,778 | 1,029 | 2,749 | 1,095 | 5 | 8 | 366 | 0 |
| GE | manufacturing | 0000040545 | 3,112 | 1,245 | 1,867 | 701 | 30 | 0 | 399 | 0 |
| DE | manufacturing | 0000315189 | 3,236 | 1,170 | 2,066 | 1,008 | 2 | 2 | 785 | 0 |
| MMM | manufacturing | 0000066740 | 2,676 | 940 | 1,736 | 836 | 19 | 0 | 350 | 0 |
| WMT | retail | 0000104169 | 1,395 | 793 | 602 | 340 | 2 | 18 | 82 | 0 |
| TGT | retail | 0000027419 | 1,192 | 821 | 371 | 226 | 0 | 3 | 112 | 0 |
| HD | retail | 0000354950 | 1,540 | 809 | 731 | 434 | 2 | 2 | 70 | 0 |
| COST | retail | 0000909832 | 984 | 730 | 254 | 156 | 0 | 2 | 42 | 0 |
| XOM | energy | 0000034088 | 2,674 | 886 | 1,788 | 652 | 4 | 0 | 414 | 0 |
| CVX | energy | 0000093410 | 3,355 | 1,259 | 2,096 | 890 | 0 | 3 | 383 | 0 |
| COP | energy | 0001163165 | 2,993 | 1,123 | 1,870 | 896 | 33 | 8 | 581 | 0 |
| SLB | energy | 0000087347 | 2,267 | 866 | 1,401 | 657 | 0 | 5 | 386 | 0 |
| DUK | utilities | 0001326160 | 11,410 | 1,250 | 10,160 | 2,872 | 25 | 2 | 1,201 | 0 |
| SO | utilities | 0000092122 | 12,011 | 1,113 | 10,898 | 4,627 | 18 | 3 | 2,938 | 0 |
| D | utilities | 0000715957 | 6,314 | 1,502 | 4,812 | 1,666 | 4 | 9 | 1,784 | 0 |
| AEP | utilities | 0000004904 | 14,108 | 1,275 | 12,833 | 4,395 | 36 | 3 | 1,988 | 0 |
| SPG | reit | 0001063761 | 3,633 | 892 | 2,741 | 674 | 4 | 5 | 618 | 0 |
| O | reit | 0000726728 | 3,013 | 977 | 2,036 | 820 | 2 | 8 | 408 | 0 |

No issuer produced a validation message or a calculation inconsistency. That is a statement about
30 large accelerated filers, not about filings in general.

## 4. Findings that changed how Atlas describes itself

### 4.1 Most of a filing is not the consolidated statement

76.9% of facts carry a dimension. For the utilities and insurers the ratio is extreme (AEP 12,833 of
14,108; Southern 10,898 of 12,011), because segment, regulatory and class-of-stock detail dominates.
Any claim of the form "the revenue for 2026 was X" is therefore a claim about *which* of these facts
was selected. This is why scope is a field on every fact and why an ambiguous scope is a refusal:
the consolidated number exists, but it is a minority of what the document reports.

### 4.2 Issuers report contradictory values inside one document

218 fact groups carry more than one value for the same concept, context and unit. Apple's:

```json
{"concept": "us-gaap:UnrecognizedTaxBenefits", "context": "c-19", "unit": "usd",
 "values": ["22487000000", "22500000000"]}
{"concept": "us-gaap:UnrecognizedTaxBenefits", "context": "c-20", "unit": "usd",
 "values": ["23200000000", "23242000000"]}
```

These are not rounding: the declared decimals are the same. They are the kind of disagreement a
resolver must refuse to average or silently order. Atlas reports `contradictory_fact_groups` per
document precisely so that a consumer can tell "one value" from "one value chosen from several".

### 4.3 Wells Fargo is a corpus defect, not a parser result

WFC yields 54 facts, 0 consolidated, 0 contexts. Its primary document in this corpus is not the
iXBRL instance — the filing's instance is a separate exhibit, and Arelle parsed the document it was
given. The issuer is kept in the corpus with its real numbers rather than dropped or regenerated,
because removing an inconvenient row is exactly the failure mode this phase is meant to avoid. Read
the WFC row as "not measured", not as "Wells Fargo discloses nothing".

### 4.4 A zero validation count is not a compliance certificate

Arelle is a validating processor and reported no errors on these documents. That supports the claim
"these 30 filings parse and validate under Arelle". It does **not** support "Atlas validates XBRL":
Atlas calls Arelle in an experiment, not in its ingestion path, and no US-GAAP Data Quality
Committee rule set was applied. DQC rules are XBRL US's, run through a Xule plugin with
regime-specific effective dates; none of that was executed here, so no DQC claim appears anywhere.

## 5. Tag mapping policy

The rule, from `src/atlas/core/concepts.py`:

> Atlas never guesses that two similarly named facts are the same economic quantity. Each canonical
> concept lists the XBRL tags it is willing to accept, **in priority order**, plus a note on what the
> mapping does and does not cover. A tag absent from this registry is not silently coerced into a
> canonical concept; it stays in the raw document and is reported as unmapped.

Consequences an integrator can rely on:

- `us-gaap:Revenues`, `us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax` and
  `us-gaap:SalesRevenueNet` are **not** interchangeable. Each is either an explicitly ordered
  candidate for a canonical concept, or it stays unmapped and is reported.
- Priority order is part of the contract: when two accepted tags are both present for the same
  concept and period, the earlier tag wins — and the fact carries its `source_concept`, so the
  choice is visible in the evidence rather than implicit in the code.
- A concept's note records sign and scope caveats (for example that a `Payments*` element is already
  a positive magnitude, so a negative source value is flagged suspect rather than flipped).
- Extension concepts (23,514 facts, 88 namespaces here) are never mapped automatically. An issuer's
  own `aapl:SomeMeasure` is reported as an extension fact.

### Cross-filer overlap

Across the 30 documents there are 8,807 distinct concepts; only 27 appear in all 30. They are
`dei:` document metadata and `ecd:` compensation flags — `dei:DocumentPeriodEndDate`,
`dei:EntityPublicFloat`, `dei:EntityFilerCategory`, `ecd:NonRule10b51ArrAdoptedFlag` and similar.
No financial statement concept is universal. A resolver that assumes a common tag set across issuers
is assuming something this corpus disproves.

## 6. Reproducing

```console
$ export ATLAS_SEC_USER_AGENT='YourApp/1.0 you@example.com'
$ pip install 'arelle-release==2.47.5'
$ python experiments/phase11_1/xbrl_corpus.py
```

The script resolves each ticker's latest 10-K through EDGAR submissions, fetches the primary
document, loads it with Arelle, and writes `artifacts/phase11_1/xbrl_corpus.json`. It needs network
access and an SEC-compliant `User-Agent`; do not send `Accept-Encoding: gzip` (the standard library
will not decode it). Documents are cached in a temporary directory and deleted.

## 7. Limits

- 30 large accelerated filers, one filing each, one point in time. No small filers, no foreign
  private issuers, no 20-F/40-F, no financial statements in an exhibit rather than the primary
  document (which is why WFC is empty).
- No DQC rule execution, no IFRS taxonomy, no XBRL Formula assertions, no taxonomy-version pinning
  per filing.
- No as-filed versus extracted reconciliation: this measures the documents, not whether Atlas's
  ingestion of `companyfacts` reproduces them.
- Restatement detection in this corpus is limited to amendments for the same period; none were
  present, so the corpus says nothing about restatement handling.
- The corpus is a measurement harness, not part of the shipped ingestion path. Nothing here changes
  what `atlas sec sync` does.
