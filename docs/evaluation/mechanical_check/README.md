# Mechanical gold check (ATL-GT-001)

Small, offline check of the mechanical-gold procedure in
[`../ATL-GT-001-PROTOCOL.md`](../ATL-GT-001-PROTOCOL.md) §3.

It reads only committed fixtures:

- `fixtures/answer_semantics/holdout_questions.json`
- `fixtures/answer_semantics/holdout_facts.json`

It does not download a filing, call a model, or write a fixture.

## Run

```bash
python -m pytest docs/evaluation/mechanical_check/test_derive_gold.py -q
python docs/evaluation/mechanical_check/derive_gold.py
```

## What it proves, and what it does not

It proves that, on these 47 answerable items:

- 59 printed cells equal their same-accession XBRL fact exactly after applying the printed
  scale (`59/59` pairs);
- 12 percentage-change answers recompute exactly from the printed operands and agree with the
  same computation over XBRL;
- 7 structural-absence items have no printed cell and no same-accession gross-profit fact;
- planted 100× scale errors, wrong accessions, wrong periods, conflicting dimensional facts
  and zero denominators are refused, not guessed.

It does **not** prove that the gold is independent of the person who authored the fixtures.
That author is the same person who built the resolver. The items are a test of the procedure,
not a confirmation cohort.

## Design rule

A disagreement between the printed path and the XBRL path is never reconciled. It is a
refusal with a reason code, and the item leaves every denominator.
