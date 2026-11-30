# Filing-instance selection fixture

A synthetic reproduction of the Wells Fargo defect found in Phase 11.1. The documents here are
invented; no filing text is copied and the accession number is a placeholder.

The SEC's submission metadata names one *primary document* per filing. For Wells Fargo's fiscal
2025 10-K that document (`wfc-20251231_d2.htm`) is a cover page: `dei` facts only, no
`xbrli:context`, no units. Phase 11.1 loaded it and recorded 54 facts for the whole filing.

This fixture reproduces the shape with three documents and an `index.json` in the SEC's
`directory.item` form:

| File | Shape | Usable instance |
| --- | --- | --- |
| `cover.htm` | `ix:nonNumeric` cover facts, no context block | no |
| `instance.htm` | `xbrli:context` + `ix:nonFraction` facts | **yes** |
| `exhibit.xml` | an agreement exhibit, no XBRL marks | no |

`tests/test_xbrl_instance_selection.py` asserts that selection picks `instance.htm`, refuses when
only unusable documents are present, and resolves ties by name.
