# AtlasBench development bootstrap

This directory contains entirely synthetic development data, not a real-world benchmark or private held-out evaluation. It exercises as-of retrieval, revisions, arithmetic, evidence identity and abstention. The deterministic issuer split prevents same-issuer train/dev overlap but templates repeat across splits. No human validation or claim of financial realism. All examples are public and must never be treated as secret test questions.

Run `node benchmarks/atlasbench/generate.mjs --check` from the repository root. Run without --check to regenerate. Node 18+; no dependencies. `facts.jsonl` is the evidence corpus and `tasks.jsonl` includes questions, labels and evidence IDs; an evaluator must remove answers and evidence labels before sending tasks to a system. The validator recomputes labels using the evidence corpus; it is not independent human validation.

Next: acquire a pinned SEC Company Facts snapshot locally, record SHA-256 and source terms, generate only unambiguous annual USD facts with explicit availability dates, retain accession identifiers, and independently validate against original filings. Do not infer availability from fiscal end dates. Quarantine conflicts and missing data. Source registry lists external benchmarks for comparative evaluation only; no external data is included. Separate real held-out evaluation by issuer, filing and time; never publish private labels or upload third-party material without rights review. 

The synthetic fixtures and code follow the repository license. No commercial rights are asserted over third-party data. 
