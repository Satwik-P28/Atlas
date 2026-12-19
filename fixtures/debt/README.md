# Debt fixtures (ATL-WO-1)

Each case directory has deterministic companyfacts/submissions payloads, inert
`_atlas_debt_support` annotations, and `expected.json` with typed result expectations.
The GOOGL case uses the archived `fixtures/sec_googl` payloads and a deterministic
`test-market-seed` bar; its manifest records the pinned instant and base-revision
wrong numbers. All market inputs are synthetic and labelled in the tests.
