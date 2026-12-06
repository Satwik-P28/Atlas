# AtlasBench development bootstrap

This directory contains entirely synthetic development data, not a real-world benchmark or private held-out evaluation. It exercises as-of retrieval, revisions, arithmetic, evidence identity and abstention. The deterministic issuer split prevents same-issuer train/dev overlap but templates repeat across splits. No human validation or claim of financial realism. All examples are public and must never be treated as secret test questions.

Run `node benchmarks/atlasbench/generate.mjs --check` from the repository root. Run without --check to regenerate. Node 18+; no dependencies. `facts.jsonl` is the evidence corpus and `tasks.jsonl` includes questions, labels and evidence IDs; an evaluator must remove answers and evidence labels before sending tasks to a system. The validator recomputes labels using the evidence corpus; it is not independent human validation.

Next: acquire a pinned SEC Company Facts snapshot locally, record SHA-256 and source terms, generate only unambiguous annual USD facts with explicit availability dates, retain accession identifiers, and independently validate against original filings. Do not infer availability from fiscal end dates. Quarantine conflicts and missing data. Source registry lists external benchmarks for comparative evaluation only; no external data is included. Separate real held-out evaluation by issuer, filing and time; never publish private labels or upload third-party material without rights review. 

The synthetic fixtures and code follow the repository license. No commercial rights are asserted over third-party data. 

## Real financial development benchmark

The archived SEC-derived public development candidates comprise 318 initial tasks and 2,592 expanded tasks across 20 issuers. Source blobs and accessions are pinned; candidate labels are not independently verified against filings. Reproduce reconciliation with `python benchmarks/atlasbench/verify_real_dev.py` and `python benchmarks/atlasbench/verify_expanded_dev.py`.

Export question-only records with `python benchmarks/atlasbench/evaluate.py export --file /tmp/atlasbench-questions.jsonl`. A system submits JSONL records containing id, integer answer (USD), and accessions (list of accession strings). Score with `python benchmarks/atlasbench/evaluate.py score --file predictions.jsonl`. Report answer exactness, required evidence group coverage, citation precision, joint correctness and issuer-macro joint correctness. Missing submissions are scored zero. Alternative accessions for the same observation are permitted. Citation scores are accession-level, not exact document span validation. The self-test uses gold-label and empty controls only, not a model or retrieval baseline.

## Bulk acquisition

Use the AtlasBench bulk SEC workflow with an operator-provided ATLAS_SEC_USER_AGENT. It reuses the existing rights-controlled data engine and verifies source hashes. It publishes aggregate manifests by default; candidate artifact publication is explicit. Public development labels must not be reused as secret holdout. Do not imply commercial rights over raw issuer material or transfer the data to Hugging Face without reviewing the source-specific terms. 
