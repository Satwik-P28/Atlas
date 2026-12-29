# GitHub profile recommendations for `Satwik-P28`

Status: **owner review only.** This file proposes profile text and ordering. It changes no
GitHub setting. Observed public profile state on 2026-12-28: name, bio, location, company and
blog are empty; 12 public repositories are listed.

Observed public repositories relevant to this recommendation (from the GitHub API):

| Repository | Current public description | Current topics |
| --- | --- | --- |
| `Atlas` | `Atlas: The Evidence-First Financial Research Operating System.` | `citations`, `financial-research`, `mcp`, `provenance`, `python`, `research-tooling`, `sec-filings` |
| `tracejit` | `Reuse unmodified Linux x86_64 commands only when observed dependencies still pass synchronous guards.` | `caching`, `dependency-analysis`, `developer-tools`, `incremental-computation`, `landlock`, `linux`, `memoization`, `performance`, `process-tracing`, `ptrace`, `rust`, `seccomp`, `systems-programming` |
| `cdg-evidence-retrieval` | none | none |
| `ReForge` | `Compose reusable software capabilities into independently runnable applications, with deterministic behavior and built-in verification.` | none |

## 1. Recommended bio

GitHub bio limit is 160 characters. Proposed:

```text
I build local-first tools for verifiable software and financial evidence. Atlas (Python, MCP) and TraceJIT (Linux systems).
```

Character count: 128. This states what the repositories actually contain. It does not claim a
job title, employer, degree, adoption or accuracy result that is not on the profile.

Optional variant if `cdg-evidence-retrieval` is made public-ready with its own description:

```text
Local-first tools for verifiable financial evidence and software. Atlas (Python, MCP), TraceJIT (Linux), and evidence retrieval.
```

Do not describe Atlas as a signed system, an investment product or a production trading tool.
Atlas is an experimental public preview (`docs/RELEASE_READINESS.md`).

## 2. Profile README outline

Create a repository named `Satwik-P28/Satwik-P28` with `README.md`. Suggested structure:

1. **Header.** Name, one-line bio from section 1, no decorative badges that imply adoption or
   rankings.
2. **What I build.** Three short bullets, each linking to the repository:
   - **Atlas** — local-first financial research terminal and MCP server. Traces numbers to SEC
     filing cells and verifies source-pinned answer certificates offline. Python, Apache-2.0,
     experimental public preview.
   - **TraceJIT** — Linux x86_64 command reuse guarded by observed dependencies. Rust, systems.
   - **Evidence retrieval** — `cdg-evidence-retrieval`. Use only the owner-written description;
     the repository currently has none, so do not invent claims for it. If it is not ready to
     describe, leave it out of the profile README and keep it unpinned.
3. **How I work.** Three short principles that match the code: local-first by default,
   evidence and provenance linked to each result, negative results kept and reported.
4. **Current focus.** One honest line: Atlas `0.3.0b1` is an experimental public preview; the
   verifier establishes source identity and arithmetic, not economic truth or investment merit.
   No independent human financial-QA evaluation has been run.
5. **Links.** GitHub profile, Atlas docs site (<https://satwik-p28.github.io/Atlas/>), contact
   method if the owner wants one.

Keep the README under one screen. Avoid vague superlatives; no file or test supports them.

## 3. Pinned repository order

Recommended order:

1. **Atlas** — the largest documented public project and the one with a live docs site, PyPI
   package, MCP server and verifier.
2. **tracejit** — a distinct systems project with a clear, factual description.
3. **cdg-evidence-retrieval** — pin only after the owner adds a factual description. The repo
   currently has no description or topics, so a pin today sends visitors to an unexplained
   repository without overstating it.
4. **ReForge** — optional fourth pin; it has a factual description about deterministic
   applications with built-in verification.

Do not pin forks (`pytorch`) or repositories without an owner-written description unless the
owner first adds one.

## 4. Presenting Atlas next to TraceJIT and the evidence retrieval work

- Use the same pattern for each project: what it does, language, license, status. Example:
  - `Atlas` — verifiable financial evidence; Python; Apache-2.0; experimental public preview.
  - `TraceJIT` — guarded reuse of Linux commands; Rust; state the license from its repository.
  - `cdg-evidence-retrieval` — only after the owner writes its description. Do not describe it as
    part of Atlas, a product, or a signed system unless its repository proves that.
- Separate the domains explicitly in the profile README: financial evidence (Atlas), systems and
  process tracing (TraceJIT), and evidence retrieval (only if described). This avoids implying
  that all repositories are one product or that one project's results transfer to another.
- Do not use star counts, downloads or adoption as proof of quality. Those numbers are not
  evidence of correctness.
- Link Atlas documentation rather than repeating controlled claims on the profile. The README,
  `docs/KNOWN_LIMITATIONS.md` and `docs/RELEASE_READINESS.md` are the sources of truth.

## 5. Owner actions needed

These are profile and repository settings, so the owner must apply them:

1. Set the bio (after review).
2. Create and publish the `Satwik-P28/Satwik-P28` profile README.
3. Pin repositories in the order above.
4. Add a factual description and topics to `cdg-evidence-retrieval` before presenting it, or
   leave it unpinned.
5. Apply or decline the metadata proposals in
   [GROWTH_METADATA_PROPOSALS.md](GROWTH_METADATA_PROPOSALS.md).
