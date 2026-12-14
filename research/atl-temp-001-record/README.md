# ATL-TEMP-001 record — published here in ordered sections

This folder holds the record **ATL-TEMP-001**, revision r3, dated 2026-12-14: *Is the fiscal year in the
question? A provenance split and the price of using it*. The record is research only. No product change, no
manuscript work. `main` is untouched.

The record was published here as ordered sections, not as one file, because a single 55 KB API request is
truncated by the client that writes it. Nothing else changes: the parts are the record.

## Correction r4 — how the result is now described

An independent review of the run returned CHANGES REQUIRED. The result is described only as:

> One run of M1 on 180 generated questions over 90 unseen filings, against a random
> 10-document order, where every question states the target year, raised `document@1` from
> 20/180 to 63/180; this is a gain over a random list, not over Atlas or BM25, and it is not
> independent confirmation.

The baseline order is hash-random, not retrieval. Every question states the year because the
generator inserts it. 0 broken is structural for this design. `ev@1` and `ev@5` rose, so the
evidence-harm claim is not confirmed on this set. Do not call the run an improvement over
retrieval. Read [correction-r4.md](correction-r4.md) for the limits and the changes, and
[v3-fields.md](v3-fields.md) for the V3 fields, before using any number from the run.

The full sealed output is [sealed-m1-run-full.json](sealed-m1-run-full.json). It replaces the
6,197-byte `sealed-m1-run.json` as the output of record. The runner is
[run-sealed-m1.py](run-sealed-m1.py).

| Addendum file | Bytes | Git blob |
| --- | --- | --- |
| `correction-r4.md` | 7,585 | `4d29909606eb7206677cdec60ae3e46db7f5264a` |
| `v3-fields.md` | 2,084 | `92c06e5ed9fc89af546e9242c2271b38aadd4d16` |
| `sealed-m1-run-full.json` | 8,518 | `5392d31eb7df5d75d6f2f97c305d0682ad2eb24b` |
| `run-sealed-m1.py` | 9,132 | `f97a39a5838a97877bd030c156dc35e8af1b95e9` |

## Canonical single file

| Field | Value |
| --- | --- |
| Repository | `Satwik-P28/Atlas-development` |
| Branch | `research/atl-temp-001` |
| Commit | `e9ece7e724d6b86e711be3371ca5db2531bfdca8` |
| Path | `research/atl-temp-001.md` |
| Size | 55,046 bytes |
| Git blob | `96b09bdf32f05f096a736f7d57cdb5151a1fcc34` |
| SHA-256 | `f16ddc5ad09bd048c7cdacd3a07859a48b12d72fcb609762024f17837fe0c950` |

## Parts, in document order

Each part is cut only at a line boundary. Each is under 10,000 bytes. Nothing is cut, reworded, reordered or
summarised.

| Part | Bytes | Git blob |
| --- | --- | --- |
| `part-01.md` | 9,477 | `63861d200f3f01e1de96d37576a29c565f62a576` |
| `part-02.md` | 9,500 | `de28441f45a325175ef253b3c7b5ab13e13e1ef2` |
| `part-03.md` | 9,481 | `0c028f2190b1fa8c9d230d4dd1747b577f26c1a8` |
| `part-04.md` | 9,398 | `0333d8011652c89531e56409ea9ff6c25e218f6e` |
| `part-05.md` | 9,500 | `9f05b8a37091f5d859425349d8903f7098aeb8ac` |
| `part-06.md` | 7,690 | `5d1995597d328f36f8676ba6db0441ae258833f9` |

Total: 55,046 bytes over 6 parts.

## Concatenation

```bash
cat part-01.md part-02.md part-03.md part-04.md part-05.md part-06.md > atl-temp-001.md
sha256sum atl-temp-001.md
git hash-object atl-temp-001.md
# f16ddc5ad09bd048c7cdacd3a07859a48b12d72fcb609762024f17837fe0c950
# 96b09bdf32f05f096a736f7d57cdb5151a1fcc34
```

Concatenating the parts in order reproduces the canonical bytes byte for byte: same 55,046 bytes, same
SHA-256 `f16ddc5a…c950`, same git blob `96b09bdf…cc34`. The parts carry no header, footer, separator or
annotation, so the concatenation is the file.

## What the record says, in one line

On the exposed set the asked fiscal year is stated in the question for 26 of the 27 ordering failures; a rule
that reads only the question and the candidate list (M1) recovers 26 and breaks none; and every rule that fixes
the order loses evidence. The single run of M1 on the sealed set is frozen in §7 of the record, with R1
withdrawn, and had not been run when this part set was published.
