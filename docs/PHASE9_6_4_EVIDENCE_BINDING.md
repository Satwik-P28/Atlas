# Phase 9.6.4 — Evidence Binding

## Contract

`ResolvedFinancialInput` (frozen, slotted dataclass) carries issuer, concept, document, accession,
table, unit, cell id, row/column, period, currency, scale, value, raw text, table hash, statement
title/family/scope, availability, rights, resolver version and the selection rationale. It also
carries footnote references, matched footnote content and the interpretation-support status.
`bind()` returns `None` for ambiguous or unresolved resolutions, so an ambiguous fact can never be
compiled.

## Execution

`FinancialAnswerEngine.lookup_bound / percentage_change_bound / ratio_bound / margin_bound` consume
bindings and never search the corpus again. The public `lookup(...)` API is unchanged for backward
compatibility.

## Revalidation before execution

`validate_binding(binding, cutoff)` checks: document exists, issuer matches, accession matches,
availability is not after the cutoff, table exists, table hash matches, unit id matches, the bound
period appears in the stored table, the stored cell at (row, column) equals the bound raw text, the
unit hash exists and the bound value equals the parse of the raw text (recognised footnote markers
separated, raw text unchanged). It re-derives scale, currency, period and reporting scope from
stored tables and units, and rejects a binding whose declared metadata disagrees with the source.
It also re-derives footnote references, content and qualification from the stored source and
rejects a binding that dropped or changed them. Any problem yields `input_unverified` with the
problem list in `context.problems`; footnote-specific problems yield `footnote_unresolved`,
`footnote_qualification` or `footnote_scope_change`.

Certificates retain the original printed raw text with markers, the parsed value, the matched
footnote content and interpretation-support status in `input_bindings`. Source manifests derive
the pinned raw text, value and footnote evidence from the stored source table and ingested rows,
not from a caller-supplied binding's declared claims.

Strict certificate verification reconstructs the evidence binding from the trusted snapshot
instead of trusting declared content: printed cell text, row/column coordinates and row label,
markers on the value, row label or column header, associated footnote text and printed location,
units/scale/currency, reporting period, reporting scope (from the snapshot title, caption and
table content), parsed value, and source/table digests. A declared scope that contradicts the
snapshot scope makes verification INVALID. Conflicting definitions for one marker are refused
regardless of order. A re-fingerprinted certificate or
manifest with a forged, conflicting or qualifying note therefore fails source verification. Arithmetic-only verification (no trusted
snapshot) checks declared footnote content for internal consistency only and reports it as
`declared_only_not_source_verified`; it never claims footnote authenticity, association,
preservation or materiality as verified. Snapshot-verified footnote correspondence is reported as
`snapshot_verified_association_and_content` and still does not establish economic materiality.

## Fault injection

`tests/test_phase9_6_4_binding_and_geometry.py` tampers value/raw, table hash, period, issuer and
table id, and moves the cutoff before availability. All six produce `abstained` /
`input_unverified`; the untampered binding answers 34,229 with the same table and cell ids.
