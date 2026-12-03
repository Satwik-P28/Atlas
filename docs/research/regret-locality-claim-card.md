# RQ-ATLAS-001: regret locality (provisional)

Source: PR #72, source checkpoint `a6b0f12e03da12361dd877494f7c8465041751be`; reported artifact ID `15746290965`. Actual run `47146024864`, artifact `15746290965`, archived execution commit `3cdb87e6fe84156af4c2587bf33d2abcd89b670f`, ZIP SHA-256 `db22e4e969ab4fac2e07464ec87a90d635736c689017904229a7b0f76ecad895`. The archive CRC, inner manifest and exact rational outputs were independently inspected.

## Scoped claim
For the reported finite synthetic box example with fixed zero slack costs, one-hop local regret is 2/5, global vertex regret is 4/5, and the continuous minimax optimum is 12/25 at (2/5,2/5). The exact values were independently reconstructed from the stated uncertainty box and feasible vertices. The example illustrates that local regret need not equal global regret in this specific setup; it does not establish a general theorem, production validity, financial performance, or mathematical novelty.

## Reproduction
In a clean checkout of the source checkpoint, run `python scripts/falsify_regret_locality.py`. Record interpreter/dependencies, exit status, exact rational outputs, run/job IDs and SHA-256 of raw artifacts. Independently enumerate all box vertices and solve the continuous minimax problem using an exact rational epigraph LP; verify feasibility and matching lower bound. Include a negative control where local and global regret coincide. Do not alter existing data or evaluator. Treat the existing example as development evidence, not unseen confirmation.

## Novelty and limitations
Known general methods: minimax optimization, vertex enumeration and epigraph LP. Closest primary-literature comparison (including midpoint/separable methods): UNVERIFIED. System-specific counterexample: provisional. General locality failure rates, near-singular behavior and production relevance: unsupported. Decisive missing comparator: independent exact rational LP plus vertex enumeration on the existing example, with explicit objective and feasible set reconstructed from source. Acceptance gate: exact agreement on all three reported values and optimizer feasibility, nonvacuous negative control, raw artifact digest and independent review. No publication promotion until these gates and primary literature audit are complete.

AI-assisted draft; human author review required. No manuscript changes or submission.


## Independent rational epigraph certificate (interactive review)

The four corner scenarios, ordered (--), (-+), (+-), (++), have nonnegative dual weights (9/25, 6/25, 6/25, 4/25). They sum to one and their weighted cost coefficients are zero in both decision coordinates. Their weighted regret is therefore constant 12/25 for every feasible decision. Maximum regret dominates this convex combination, giving a global lower bound; at x=(2/5,2/5), every scenario attains 12/25. This is a direct primal-dual epigraph certificate, not a floating-point grid approximation. Independent exact Python Fraction calculations confirmed local regret 2/5, global regret 4/5, and the lower bound and attainment. As a nonvacuous control, removing the (-- ) uncertainty corner (both negative coordinates) yields local and global regret 2/5 at the nominal origin. This local interactive computation is not a separate archived hosted reproduction.

Merged PR #77 also checks the scaled nonnegative integer-grid bound in Lean 4.19.0. It does not establish a general continuous robust optimization theorem. Prior-art review remains unresolved; this file may be archived as a scoped claim card, not promoted as a publication or novelty claim.
