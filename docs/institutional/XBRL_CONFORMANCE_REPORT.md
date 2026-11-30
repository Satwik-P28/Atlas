# XBRL conformance report (Phase 11.2)

Atlas now runs Arelle as an **optional reference implementation** behind
`src/atlas/institutional/arelle_adapter.py`, checks each filing it ingests against Arelle's parse,
and records what the check does and does not establish.

## What the adapter does

`available()` reports whether Arelle is installed; `validate()` accepts an inline or plain XBRL
document and returns a report with these checks:

| Check | Passes when | Note |
| --- | --- | --- |
| `inline_xbrl_extraction` | Arelle extracted at least one fact and one context | facts and context counts are reported |
| `dimensional_contexts` | every extracted fact resolves to a context | the number of contexts carrying a dimension is reported |
| `calculation_relationships` | no summation group disagrees with its parent | `not_applicable` (not `pass`) when the filing has no calculation linkbase |
| `duplicate_fact_consistency` | no group is a `genuine_contradiction` | uses the same classifier as `atlas.institutional.fact_consistency` |
| `units_and_decimals` | no numeric fact is missing a unit | facts declaring no `decimals` are counted separately |
| `custom_taxonomy_extensions` | always | extension namespaces are recorded, never merged into a standard concept |
| `dqc_rules` | **never** — always `not_run` | the DQC plugin needs its rule taxonomy, which the adapter does not fetch |

The report's `ok` property is true only when every check that ran passed: a skipped check is not a
pass. `status` is `validated`, `not_available` or `unloadable`, and never `passed`.

`dqc_rules: not_run` is deliberate. Atlas does not ship the XBRL US Data Quality Committee rule set,
and reporting a rule suite as "passed" without running it is exactly the kind of claim this phase
exists to remove.

## What a passing check does not mean

**Arelle conformance is not economic correctness.** A filing can be perfectly formed XBRL and still
report a figure that is arithmetically inconsistent with the same company's other disclosures, in the
wrong unit, or for the wrong period. The adapter reports document properties only; no release note
may describe a conformance run as evidence that the numbers are right.

The separation in Atlas is:

- **Conformance** (this report): the document parses, contexts resolve, units exist, calculation
  linkbases agree. A technical property of the document.
- **Normalisation** (`FINANCIAL_NORMALIZATION_AUDIT.md`): the same economic fact appears twice with
  different numerals, and Atlas either reconciles it under declared precision or reports a defect.
- **Economic correctness**: whether the number is the right number. Atlas has no oracle for this and
  does not claim one. The certificate path establishes that a reported value is traceable to pinned
  source bytes and that the arithmetic over it can be re-run; it does not establish that the source
  figure is right.

## Results on the corpus

The adapter was exercised on the Phase 11 corpus through `experiments/phase11_1/xbrl_corpus.py` and
on targeted fixtures. Findings that changed code:

1. **Bare-string diagnostics were being dropped.** Arelle's `model.errors` mixes objects with bare
   strings such as `ix11.12.1.2:missingReferenceTargets` and `lxml.SCHEMAV_ELEMENT_CONTENT`. The
   Phase 11 extraction iterated objects only, so those diagnostics never reached a report.
   `_messages` now records both, and `tests/test_arelle_adapter.py` (11 tests) pins it.
2. **Two SEC transforms are not evaluated by Arelle 2.47.5.** `ixt-sec:duryear` and
   `ixt-sec:durwordsen` produce `(ixTransformValueError)` placeholders instead of durations. Seven
   duplicate groups in the corpus are affected. This is a reference-implementation limitation;
   Atlas records the affected groups as not assessed rather than as filing defects.
3. **A zero-context document is not a filing's XBRL instance.** WFC was selected by document size
   and yielded 54 facts and no contexts. Content-based selection fixed it (7,544 facts, 1,810
   contexts). See `FINANCIAL_NORMALIZATION_AUDIT.md`.

## Reproducing

```bash
pip install arelle                            # the adapter is optional
python experiments/phase11_2/wfc_instance_defect.py     # instance selection on one filing
python experiments/phase11_1/xbrl_corpus.py --only WFC  # single-filing corpus run
python -m pytest tests/test_arelle_adapter.py tests/test_xbrl_instance_selection.py -q
```

Arelle is optional: without it, `available()` returns `False`, `validate()` reports
`not_available`, and no other Atlas path changes behaviour.

## Limits

- Arelle version exercised: **2.47.5**. Behaviour of other versions is not measured here.
- One 10-K per issuer; no 20-F, no 40-F, no quarterly filings, no proxy statements.
- Calculation-relationship checks are `not_applicable` for filings that omit the calculation
  linkbase rather than being inferred.
- The adapter validates documents; it does not validate a *series* built from several filings, and a
  series-level inconsistency therefore cannot be caught by this check.
