# RQ-ATLAS-001: regret locality (provisional)

Source: PR #72, source checkpoint `a6b0f12e03da12361dd877494f7c8465041751be`; reported artifact ID `15746290965`. Raw artifact hash and run/job linkage have not been independently inspected in this intervention.

## Scoped claim
For the reported finite synthetic box example with fixed zero slack costs, one-hop local regret is 2/5, global vertex regret is 4/5, and the continuous minimax optimum is 12/25 at (2/5,2/5). These are reported exact values, not independently reconstructed observations. The example illustrates that local regret need not equal global regret in this specific setup; it does not establish a general theorem, production validity, financial performance, or mathematical novelty.

## Reproduction
In a clean checkout of the source checkpoint, run `python scripts/falsify_regret_locality.py`. Record interpreter/dependencies, exit status, exact rational outputs, run/job IDs and SHA-256 of raw artifacts. Independently enumerate all box vertices and solve the continuous minimax problem using an exact rational epigraph LP; verify feasibility and matching lower bound. Include a negative control where local and global regret coincide. Do not alter existing data or evaluator. Treat the existing example as development evidence, not unseen confirmation.

## Novelty and limitations
Known general methods: minimax optimization, vertex enumeration and epigraph LP. Closest primary-literature comparison (including midpoint/separable methods): UNVERIFIED. System-specific counterexample: provisional. General locality failure rates, near-singular behavior and production relevance: unsupported. Decisive missing comparator: independent exact rational LP plus vertex enumeration on the existing example, with explicit objective and feasible set reconstructed from source. Acceptance gate: exact agreement on all three reported values and optimizer feasibility, nonvacuous negative control, raw artifact digest and independent review. No publication promotion until these gates and primary literature audit are complete.

AI-assisted draft; human author review required. No manuscript changes or submission.
