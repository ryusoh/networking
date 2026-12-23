---
name: sibling-repo-sync
description: Propagate a tooling/gate improvement from this repo to the sibling repos (fund, anki, ryusoh.github.io) — adapt, don't copy
argument-hint: "[what to sync, e.g. 'the complexity gate' or 'depcheck']"
---

## Select targets

For a manual request, use the specified improvement and scope. For an automatic
run, use the verified networking diff. Ignore incidental edits, generated
copies, application features, data and research. Respect user scope and each
repo's approval requirements. Never launch a second sync from an incoming one.

Before reading other repositories, match the improvement to known stacks.
All three targets share agent tooling. Fund has a dashboard and Python data
pipeline, Anki has JS and Python addons, and ryusoh.github.io has a static JS
site with Python tooling. Stop if no target fits.

Read only matching profiles under `.agents/skills/sibling-repo-sync/references/`
from the networking repo root (`fund.md`, `anki.md`, `ryusoh.github.io.md`).
Check each candidate's current `AGENTS.md`, `Makefile` and relevant source.
Skip equivalent implementations and targets without a concrete use.

## Shared sibling traits vs. fund-only quirks

- **`networking`, `anki`, and `ryusoh.github.io`** generate `.claude/commands/`
  via `tools/sync_commands.py` with a naive `content.split("---", 2)` parser —
  omit `---` horizontal rules in skill bodies (`anki` also expects single-line
  `description`/`argument-hint` frontmatter). `fund` uses
  `scripts/sync_commands.py` with proper frontmatter parsing.
- **Fund-only (absent in `networking`, `anki`, `ryusoh.github.io`):**
  `.husky/pre-push` fast-forward/deletion guard,
  `.github/workflows/commit-lint.yml` +
  `scripts/agents/check_commit_message.py` (keep commit-title guidance generic
  per target `AGENTS.md`). Jules routines were retired across all four repos in
  November 2026.
- **Lint targets must never include gitignored cache dirs** (`.agents/state/`
  holds sibling-repo sync copies; a gate that globs them lints another repo's
  files — fund's markdownlint went red this way on 2026-12-09). Current
  protections: `fund` — `.markdownlint-cli2.jsonc` `gitignore: true` (CLI2
  ignores `.markdownlintignore`), plus `.agents/state/**` in
  `eslint.config.cjs`/`.stylelintignore`; `ryusoh.github.io` — CLI-glob
  `"#.agents/state/**"`, same eslint ignore, `.agents/state/` in
  `.prettierignore`; `anki` — md tools take `git ls-files` lists, prettier
  uses `--ignore-path .gitignore`, plus `.agents/state/**` in
  `eslint.config.cjs`; `networking` — no md linter, `.prettierignore` covers
  `.agents/state/`. When adding a gate, prefer gitignore-aware targeting or an
  explicit ignore entry for `.agents/state/`.
- For changes to this skill, adapt the source guidance to each applicable
  target's perspective in the same run.

## Process

Delegate only to applicable siblings. Mark each assignment as an incoming sync
with no further propagation. Use one subagent per target to research, edit and run scoped fast
checks in parallel, **but serialize `npm install` / uncached `npx` calls
(shared `~/.npm` cache lock) and the final full-repo CI-parity gate (one repo
at a time) to avoid cache-lock hangs and CPU oversubscription on the shared
host**. When installing npm devDependencies, pass `--prefer-offline --no-audit
--no-fund` with a bounded timeout. Brief each with:

1. **Reference implementation:** concrete files in `~/dev/networking` carrying
   the pattern (config, Makefile target, hook, doc).
2. **Adapt to the target:** measure rules/ceilings against the target's own
   structure and `AGENTS.md` — drop decorative rules that match nothing it
   cares about, and enable checks that fit (e.g. `no-cross-page-imports`
   dropped where no `js/pages/` exists; Python import-linter enabled in `anki`
   where real packages exist).
3. **Wire into the real CI gate:** read `.github/workflows`, `Makefile`, and
   `.pre-commit-config.yaml` first so the check runs in the actual CI path.
4. **Baselines and ratchets:** for legacy violations, pair error severity with
   a shrink-only baseline (ESLint bulk suppressions model); zero violations
   ships baseline-free.
5. **Probe protocol:** append a violating probe to a tracked file → confirm
   gate fails → `git restore` → confirm gate passes and `git status` is clean
   (let restore errors surface rather than masking with `|| true`).
6. **Dependency-cruiser alias proof:** wire aliases via a webpack-config stub
   (avoids TS v7's `missing-typescript-transpiler` warning on
   `options.tsConfig`; `enhancedResolveOptions` rejects alias keys). Prove
   resolution by comparing `"N modules, M dependencies"` with and without
   aliases — identical dependency counts and no inflated external-node count.
   Skip stubs when a repo has no aliases.
7. **Python import-linter:** `grimp` lacks PEP 420 namespace-package support,
   so check `__init__.py` and edge visibility first; if invisible, document the
   skip with measurements and unblock criteria. Invoke via the click entry point
   (`python -m importlinter.cli` silently no-ops) and gitignore/delete
   `.grimp_cache/`.
8. **Finish per repo:** iterate with scoped checks, then run the full
   CI-parity gate once at the end sequentially across repos after parallel
   scoped edits finish (start Docker early if targeting a containerized gate;
   for docs-only changes decide whether a container run is warranted). Format
   new config files, update the repo's `AGENTS.md` and gate
   docs, leave changes uncommitted, and report: violation counts, resolution
   proof, files changed, probe exit codes, gate result, and evidenced skip
   decisions.

## After the sync & resilience

- Update the relevant reference files with any newly discovered drift; keep
  repo-specific docs inside each sibling repo.
- Because each subagent is isolated to its own repo, if a provider error kills
  parallel workers mid-flight, resume each failed worker to audit `git status`
  / `git log` and continue. Any parallel work touching `~/dev/networking`
  follows the shared checkout rules in `AGENTS.md`.
