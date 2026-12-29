# Certificate walkthrough: four outcomes from one certificate

A certificate is only useful if a third party can re-check it without trusting the system that
produced it, and if tampering with either the certificate or the source is caught. This walkthrough
runs the real `atlas verify-certificate` command four times over one synthetic certificate and
records what happens.

Everything here is in the repository: the fixture in `fixtures/certificate_walkthrough/`, the driver
in `experiments/phase11_1/certificate_walkthrough.py`, the recorded CLI responses in
`fixtures/certificate_walkthrough/verify.*.json` and the summary in
`fixtures/certificate_walkthrough/walkthrough_report.json`. The fixtures under
`fixtures/certificate_walkthrough/` need a source checkout and do not ship in the wheel.

## The fixture

A synthetic 10-K for "Synthetic Fixture Co" (`ISS-FOCUS-CERT`, CIK `0000000031`) reports net sales
of `34,229` in millions for 2022 → 34,229,000,000 USD. It is invented on purpose: a redistributable
fixture with no third-party bytes, so the walkthrough can be committed and run offline.

```
fixtures/certificate_walkthrough/
  certificate.json            # the answer certificate
  manifest.json               # the trust anchor: document digest + the pinned cell
  snapshots/0000000031-24-000099.html   # the source bytes the certificate cites
  certificate.tampered.json   # value changed to 34,999, re-signed so its fingerprint is valid
  snapshots_altered/0000000031-24-000099.html  # source bytes edited after the manifest was made
  verify.arithmetic_only.json
  verify.source_verified.json
  verify.tampered_resigned.json
  verify.altered_snapshot.json
  walkthrough_report.json
```

The manifest (`atlas.focus.source_manifest.v1`) pins the document SHA-256, the table hash, and the
cell by `(table_sha256, row, column)` with its raw text `34,229`, parsed value, row label
`Net sales`, column label `2022`, scale `6` and availability time `2023-02-10T12:15:00Z`. It states
its own limitation in the file: it is **unsigned**, it pins what the ingested document contains, and
it does not prove which bytes the SEC served.

## The four runs

| # | What is verified | Command | Exit | Status | Level |
| --- | --- | --- | --- | --- | --- |
| 1 | arithmetic only | `atlas --json verify-certificate certificate.json` | 0 | `arithmetic_only` | `ARITHMETIC_VERIFIED` |
| 2 | arithmetic + pinned source | `atlas verify-certificate certificate.json --manifest manifest.json --snapshots snapshots --strict` | 0 | `valid` | `SOURCE_VERIFIED` |
| 3 | tampered value, re-signed | `atlas verify-certificate certificate.tampered.json --manifest manifest.json --snapshots snapshots` | 1 | `invalid` | `INVALID` |
| 4 | altered source bytes | `atlas verify-certificate certificate.json --manifest manifest.json --snapshots snapshots_altered` | 1 | `invalid` | `INVALID` |

### 1. Arithmetic only — `ARITHMETIC_VERIFIED`

```console
$ atlas --json verify-certificate fixtures/certificate_walkthrough/certificate.json
```

The certificate is internally consistent: its fingerprint matches its own contents, the requirement
and the typed computation agree on operator, concept, period and answer type, the declared concept
list matches the bound inputs, and an independent exact-fraction reimplementation reproduces
`34229.00` from the inputs. Exit 0, status `arithmetic_only`.

The level is not `valid` and the output says why:

- "Requirement, computation, concept, scope and result metadata are checked for internal agreement
  only. Agreeing with each other does not establish that the concept or period is the economically
  correct reading of the statement."
- "No trusted source evidence was supplied. The computation matches the inputs the certificate
  carries; whether those inputs match the filing was not established."

This is the level most tools stop at. It is worth being explicit that a self-consistent document is
not evidence about the world.

### 2. With a pinned manifest and snapshots — `SOURCE_VERIFIED`

```console
$ atlas verify-certificate fixtures/certificate_walkthrough/certificate.json \
    --manifest fixtures/certificate_walkthrough/manifest.json \
    --snapshots fixtures/certificate_walkthrough/snapshots --strict
```

Now the checker also has an external anchor. It verifies that the snapshot bytes hash to the
manifest's `document_sha256`, that the cited table hash is the pinned one, that the cell coordinates
exist in that table, that the printed cell text is `34,229`, that the issuer id, CIK and name agree
with the pinned source, and that the arithmetic from the printed value matches the claimed result.
Every check passes, exit 0, status `valid`, level `SOURCE_VERIFIED`.

`--strict` is what makes this meaningful: without it, a certificate whose source could not be
checked is reported at a lower level rather than failing. The strict run also refuses the case where
the certificate records no document digest at all.

The remaining limitation is stated in the output and is not a formality: source verification
authenticates the printed cell, its coordinates, the document digest and the arithmetic. It does not
prove the filing's publication time, that the resolved concept is the economically intended one, or
that an unsigned manifest was authored honestly.

### 3. A tampered value that has been re-signed — `INVALID`

```console
$ atlas verify-certificate fixtures/certificate_walkthrough/certificate.tampered.json \
    --manifest fixtures/certificate_walkthrough/manifest.json \
    --snapshots fixtures/certificate_walkthrough/snapshots
```

This is the interesting attack. The claimed value is changed from `34,229` to `34,999` **and the
certificate fingerprint is recomputed**, so every integrity check on the document itself passes: it
is a perfectly well-formed certificate, signed correctly, describing a number that was never
reported.

It fails anyway:

```text
status: invalid
level:  INVALID
reason: independent_arithmetic: claimed '34,999' recomputed 34229.00
exit:   1
```

The independent verifier recomputes the result from the bound source cell, and the claimed value does
not match. A fingerprint proves that a document is the one that was signed; it proves nothing about
whether the document agrees with a filing. That distinction is the whole reason the verifier
recomputes instead of checking a hash.

### 4. Altered source bytes — `INVALID`

```console
$ atlas verify-certificate fixtures/certificate_walkthrough/certificate.json \
    --manifest fixtures/certificate_walkthrough/manifest.json \
    --snapshots fixtures/certificate_walkthrough/snapshots_altered
```

Here the certificate is untouched and the **source** is edited: one digit in the archived HTML.
The document digest no longer matches the manifest:

```text
status: invalid
level:  INVALID
reason: source_bytes_sha256: bytes hash to 1964f27b24fd700ec0ddf5d5e74c7802b1c96225b118ede8c4d82639963046a5
exit:   1
```

Note that the certificate's arithmetic is still fine — it cites the original numbers. What fails is
the claim that the bytes on disk are the bytes the anchor pinned. This is why the manifest is a
separate artefact from the certificate: a certificate that pinned its own source could be re-signed
along with it, and would prove nothing.

## Reading the four cases together

| Failure mode | Caught by | Not caught by |
| --- | --- | --- |
| internally inconsistent certificate | fingerprint, agreement checks | — |
| self-consistent but unevidenced claim | level remains `ARITHMETIC_VERIFIED` | anything, if the reader ignores the level |
| edited claim, valid signature | independent arithmetic from the bound cell | fingerprint alone |
| edited source document | document digest pinned by the manifest | fingerprint alone |
| wrong concept or period | nothing automatic — stated as a limitation | — |

The last row is the honest one. No amount of hashing establishes that `us-gaap:Revenues` is the
economically intended reading of "Net sales" for this issuer. Atlas reports that as a limitation in
the verification output rather than implying the opposite.

## Running it

```console
$ python experiments/phase11_1/certificate_walkthrough.py
```

The driver builds nothing that is not in the repository: it calls the CLI four times, captures exit
code and JSON, asserts the expected status, level and failure reason for each case, and rewrites
`walkthrough_report.json`. It exits non-zero if a tamper is accepted or an expected refusal is
missing.

To verify your own certificate:

```console
$ atlas verify-certificate <certificate.json> \
    --manifest <source_manifest.json> --snapshots <dir> --strict
```

## What this does not establish

- The manifest is unsigned. Pinning a digest proves byte identity with *that* manifest, not
  authorship or honesty. A signature scheme is not implemented.
- The fixture is synthetic. Real filings exercise scale, malformed tables and multi-cell citations
  that four cases cannot.
- Availability time is pinned in the manifest here; on real ingestion it may be modelled, and then
  it is a bound rather than an observed instant.
- Verification establishes source identity and arithmetic. It never establishes economic
  interpretation.
