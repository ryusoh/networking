# Gate Internals

Implementation detail and day-one measurements for the repository's preventive
gates. This used to live in `AGENTS.md`; the binding rules still live there —
this doc is the reference for how each gate works and why it was wired.

## Work order evidence

Use one ledger per plan. Run these commands from the repository root.
Replace the example paths, gate number, diagnostics and commit with the
actual work order evidence.

```sh
ledger=.agents/state/retries.json
python3 -m tools.task_harness --state-file "$ledger" init docs/research/retries.md
python3 -m tools.task_harness --state-file "$ledger" render-worker-prompt 1
python3 -m tools.task_harness --state-file "$ledger" record-failure 1 --expected "3 retries" --actual "4 retries" --attempt "checked counter"
python3 -m tools.task_harness --state-file "$ledger" reconcile
python3 -m tools.task_harness --state-file "$ledger" record-commit 1 "$(git rev-parse HEAD)"
python3 -m tools.task_harness --state-file "$ledger" verify-all
```

Record only short, sanitized summaries after a failure. The worker sees
previous attempts. Repeating an identical failure or reaching three failed
attempts stops worker prompts for that order. Investigate before continuing.

Use **Accept** for observable behavior, **Verify** for the check command
and **Protected** for existing tracked acceptance tests that must remain
unchanged. List files on one line separated by commas. Review any contract
change in a new plan. Run checks and challenge claims with counterexamples
before recording a commit. The ledger checks Git ancestry and whether the
commit changed a scoped path. It cannot establish that the check passed.
On resume, reconcile with the original document and Git history. Report
untested behavior, assumptions, decisions and the costliest change to undo.

## PR artifacts

The [publisher](../.github/workflows/pr-artifacts.yml) refreshes open
same-repository PRs after CI and review events, on a half-hour schedule
and when dispatched manually. A push to main also refreshes the PR merged
at that commit. Each report identifies the base and head revisions. Check
both before relying on a report. Unchanged reports are skipped.

- Verification shows check counts and overall line coverage for the Jest
  and Python suites when CI has completed successfully. The Python figure
  covers the packages configured in `make test-py`.
- Architecture groups changed files by component. Review counts GitHub
  submissions and summarizes Codex status for the reported head.
- Extension changes include a synthetic dark popup palette comparing three
  hex colors from base and head when available. Check the real controls
  in Chrome and retain the live and hardware review requirements.

The writer runs trusted main code with only pull-request write access.
It reads bounded coverage numbers from CI artifact names for the matching
PR, base, head and run attempt. It never downloads CI archives or executes
PR files. The review signal job has no token permissions or checkout.
Treat reports as untrusted evidence. Missing reports and publication errors
leave approvals, merge checks and deployment unchanged.

### Optional supplemental evidence

For additional local measurements or approved recordings, run
`python3 tools/pr_artifacts.py PR SHA --evidence DIR` on an open PR.
Use the full verified head SHA. Run from a trusted checkout at that commit.
Enable Pull Request Artifacts in GitHub Feature preview
and install `gh extension install github/gh-pr-artifact` once.
Omit `--evidence DIR` for GitHub check counts alone. Add `--preview` to
validate and print Markdown locally before uploading. Inspect the Artifacts
tab after publishing. Same-name updates replace the current version for
this author. Omitted reports may remain stale. Check the SHA on every report.

Prepare a fresh private directory outside the source tree for each revision.
Write only publication-approved fields to `public.json`. Include actual
local results and measured diff coverage when available. Add review rows
from independent findings and their disposition, and architecture edges
for complex changes. Omit unused fields. The publisher defines the allowed
labels. This example shows the format.

```json
{
  "sha": "<full verified SHA>",
  "checks": [
    ["unit", "passed"],
    ["gate", "skipped"]
  ],
  "coverage": 95,
  "review": [
    ["privacy", "resolved", "medium"],
    ["coverage", "residual", "low"]
  ],
  "architecture": [
    ["popup", "extension"],
    ["extension", "storage"]
  ],
  "visual": {
    "steps": ["load", "toggle", "keyboard"],
    "before.png": "<sha256>",
    "after.png": "<sha256>",
    "demo.mp4": "<sha256>"
  }
}
```

For extension UI PRs, capture matching base and head views in a clean
Chrome profile using synthetic data.
Inspect pixels, metadata and any audio before placing the approved PNG pair
and optional MP4 beside the manifest. Record their SHA-256 digests in hex.
Digests detect changes and cannot establish privacy. Omit unsafe evidence.
Never reuse PR-supplied manifests, private reports, URLs, IP addresses,
network traces, browser history, credentials or raw logs.
Treat artifacts as untrusted data. Publication warnings leave the existing
checks, review and merge policy unchanged. Keep Chrome and hardware-only
PRs in draft until live verification.

## Working across repositories

Keep `ryusoh.github.io`, `fund`, `networking` and `anki` in one directory or
set `SIBLINGS_ROOT` to their parent. The shared Python 3 runner lives in
`ryusoh.github.io`. From this checkout, run `./siblings` for status,
`./siblings grep TEXT` for a literal search of tracked files, or
`./siblings diff` to review changes.

`./siblings check` runs `make sync-check` in sequence. Preview heavier checks
with `./siblings --repo networking --repo anki gate --dry-run`. Omit
`--dry-run` to run them serially. On macOS, the networking gate uses
`make precommit-docker`, which rebuilds local C binaries inside Linux.
Its build context contains only Dockerfile.precommit and the three dependency
manifests. Keep the copy list in sync with Dockerfile inputs. The container
trusts the mounted checkout at `/app` for Git commands. For linked worktrees
it also mounts the shared Git directory read-only at its original path.

## Dependency-structure gate (`make depcheck`)

`make depcheck` (wired into `make lint`, hence into `make precommit`) runs
dependency-cruiser over `adblock jest.setup.js` with the rules in
`.dependency-cruiser.cjs`: no circular deps and production source never imports
`__tests__`. Measured **zero violations** on day one (56 modules, 51
dependencies, fully resolved — no `couldNotResolve`), so no baseline was
needed; the gate is purely preventive. Probe-tested: a prod→test import fails
the gate; `git restore` returns green. This
wiring was done by an interactive agent explicitly directed to change
build/lint config (non-negotiable #6 permits this explicitly requested build/lint
change).

- **No alias config, on purpose:** this repo has no path aliases (no import
  map, no `jsconfig.json` `paths`, no bare specifiers). If aliases are ever
  added, resolve them via a webpack-config stub — **never** `options.tsConfig`,
  which makes dependency-cruiser look for a typescript <7 compiler (this repo
  has v7) and print a spurious "missing-typescript-transpiler" warning.
- **Python import-linter: deliberately skipped after measuring.** The
  `test-py` scope (`nas_proxy`, `retriever`, `vps_kernel_proxy` are real
  packages with `__init__.py`; `nas_tools`, `bin` are PEP 420 namespace dirs)
  was graphed with grimp (import-linter's builder): **zero** cross-top-level
  import edges across all five dirs — every package imports only itself and
  the stdlib. A `layers`/`independence` contract would gate an empty relation,
  so nothing was wired and import-linter was not added to
  `requirements-dev.txt`. Unblock condition: if real cross-package imports
  appear, revisit with a minimal contract.
- **grimp measurement gotcha:** running grimp/import-linter in the repo root
  writes a `.grimp_cache/` dir that fails `fmt-check` — measure in a venv and
  delete the cache afterwards.

## Stream-of-consciousness gate (`make thinking-check`)

`make thinking-check` (wired into `make precommit`) runs
`tools/check_thinking_comments.py`, a stdlib-only deterministic scan of all
git-tracked sources (py/js/css/c/h/sh) enforcing non-negotiable #9: Python
comments matched via `tokenize` (strings never match), JS/CSS/C via a
block-comment-aware line scan that ignores URL schemes, shell via full-line
`#` comments only, plus abandoned-test detection (pytest-collectable
`pass`/`...`/docstring-only bodies, JS `it()`/`test()` with empty callbacks).
Measured **8 violations** on day one (all in test files: coverage-chasing
"to hit line N" notes, "Let's mock ..." reasoning, one abandoned `pass`-only
test) — fixed in place, no baseline needed; the gate is purely preventive.
Probe-tested: a thinking comment plus an abandoned `pass`-only test appended
to a tracked file fails the gate; `git restore` returns green. This wiring was
done by an interactive agent explicitly directed to change
build/lint config (non-negotiable #6 permits this explicitly requested build/lint
change).

## Codex review approvals

When GitHub requires a review, the bot waits for that requirement to be met.
The job withdraws its own approval if the head changes or the verified
summary becomes missing, incomplete or blocking. It leaves human reviews
and approvals from other workflows untouched.

The [approval workflow](../.github/workflows/codex-approval.yml) runs
`tools/codex_approval.py` from trusted `main` on Codex summary updates,
a ten-minute schedule and manual dispatch. GitHub Actions must have permission
to approve pull requests. Only ready PRs from this repository into `main`
qualify. The job checks the Codex bot identity, the reviewed commit, any
security review, active holds, outstanding reviews and unresolved threads
before recording a formal approval on that commit.

Protected files receive the same automated review. The job never merges a PR.
Required human sign-off, status checks and the separate Dependabot workflow
remain independent. A dismissed bot approval stays dismissed on that commit.

## Bot PR hygiene gate (`make bot-pr-check`)

`make bot-pr-check` (wired into `make precommit` and `precommit-fix`) runs
`tools/check_bot_pr_hygiene.py`, a stdlib-only deterministic check over every
commit authored by `google-labs-jules[bot]` in `origin/main..HEAD` (falls back
to `main`), enforcing non-negotiable #11. Wording alone did not stop the empty
Typist PRs (#75, #78) here, the sibling anki repo's PR #494 (test deletions / dummy
files), or PR #178 (complexity ratchet suppression and committed pr_body.txt), so the
gate fails on bot commits that: change no files (empty commit), touch a file with zero
content lines (the placeholder/dummy pattern), delete lines from a test file — test
paths are `__tests__/` and `tests/` dirs, `test_*.py`, and `*.test.js`; bot commits
are append-only in tests, commit stray bot artifacts (e.g.
`pr_body.txt`, scratch/temp files, `*.log` or `*_output.txt` / `*_out.json` verification-run
dumps — the sibling fund repo's PR #692 shipped a 474-line `verify_output.txt` and its
PR #695 shipped ~6 MB of `eslint_out.json`), or touch `eslint-suppressions.json` without
refactoring or increase suppressions (complexity ratchet violation). Human-authored
commits are skipped: interactive agents may legitimately rewrite tests on request. CI
runs the same check on every PR (the "Reject bot PR hygiene violations" step in `ci.yml`,
next to the empty-PR guard; the checkout uses `fetch-depth: 0` so the branch commits are
visible behind the merge commit — a shallow checkout would silently no-op the check).
Tests live in `tools/__tests__/test_check_bot_pr_hygiene.py` (real git
repos in `tmp_path`, run by `make test-py`). Probe-tested: a bot-authored
empty commit fails the wired gate and a clean range passes it, with exit-code
propagation through `make` verified on a synthetic fixture repo. This wiring
was done by an interactive agent explicitly directed to change
build/lint config (non-negotiable #6 permits this explicitly requested build/lint
change).

## Markdown Unicode box-drawing gate (`make md-box-check`)

`make md-box-check` (wired into `make lint`, hence into `make precommit`, with
`--fix` wired into `make lint-fix` and `make precommit-fix`) runs
`tools/check_md_boxes.py`, a stdlib-only deterministic scan of tracked and
untracked Markdown files (excluding `node_modules/`, `venv/`, `.venv/`,
`.claude/`, `.qwen/`, `mutants/`, `reports/`, `.stryker-tmp/`, `coverage/`,
`.pytest_cache/`, `adblock/dist/`, `nas_proxy/out/`, and `research/`). It checks
closed Unicode box rectangles (`┌─┐ / │ │ / └─┘`) inside fenced code blocks for
uniform terminal display widths (accounting for wide CJK and combining
characters), while leaving open tree listings (`├──` / `└──`) and unclosed
arrows untouched. Measured **0 violations** across all non-excluded Markdown
files on day one (`--fix` required zero file edits). Tests live in
`tools/__tests__/test_check_md_boxes.py` (run by `make test-py`).

- **`markdownlint-cli2` / `MD060` deliberately skipped:** `networking` has no
  `markdownlint-cli2` dependency or `.markdownlint*` config (non-negotiable #6
  restricts unrequested package/config additions), and Prettier via
  `make fmt-check` already formats Markdown pipe tables.

## Markdown LaTeX formatting gate (`make md-latex-check`)

`make md-latex-check` (wired into `make lint`, hence into `make precommit`, with
`--fix` wired into `make lint-fix` and `make precommit-fix`) runs
`tools/check_md_latex.py`, a stdlib-only deterministic scan of tracked and
untracked Markdown files (using the same `EXCLUDED_PREFIXES` as
`tools/check_md_boxes.py`, including `research/`). It enforces GitHub GFM math
(`cmark-gfm`) compatibility: standalone `$$` fence lines separated by blank
lines for display math, no stray/unclosed `$$` delimiters, no indented `$$`
blocks inside list items, `^{\ast}` instead of `^*` inside `$...$`/`$$...$$`,
no `\_` inside inline `$...$`, no unescaped `_` inside
`\text{...}`/`\mathrm{...}`/`\operatorname{...}`, no CommonMark `_` emphasis
pairing within or across inline `$...$` spans, and no inline `$...$` inside
`**bold**` spans (while leaving fenced code blocks, inline code spans, and
currency `$` prose untouched). Measured **1 violation** on day one
(`docs/research/research-agent-spec.md:145`, single-line `$$S = ...$$`) — fixed
in place via `--fix`, zero violations afterwards. Tests live in
`tools/__tests__/test_check_md_latex.py` (run by `make test-py`).

## Documentation-structure gate (`make docs-check`)

`make docs-check` runs `tools/doc_structure.py check`, a stdlib-only audit of
living documentation. It enforces the `docs/*.md` plus `docs/research/**/*.md`
layout, lowercase kebab-case prose filenames, resolvable repo-local Markdown
links, portable citations (no machine-specific `file://` links outside code
examples), and `docs/README.md` coverage when that index exists. Historical
research prose remains readable but is not treated as a live link contract.
The target is wired into `make lint`, hence both `make precommit` and
`make precommit-fix`. Measured zero violations on the existing docs tree; a
broken-link probe fails the gate and `git restore` returns it to green.
`tools/doc_structure.py move` provides a dry-run-by-default move command that rewrites repo-local references and
relative links. Tests live in `tools/__tests__/test_doc_structure.py`.

## Harness validation gate (`make sync-check`)

`make sync-check` (wired into `make precommit` and `make precommit-fix`) runs
`tools/sync_commands.py` drift-checking plus `tools/validate_harness.py`, a
stdlib-only static validator of the `.agents/` tree. It checks:

- **Always-on byte budget:** `AGENTS.md` + `.agents/rules/*.md` total UTF-8
  bytes capped at `16_384` (measured **12,318** bytes: `AGENTS.md` 5,057 + rules
  7,261).
- **Skill contracts:** each `.agents/skills/<name>/SKILL.md` exists, matches
  its directory name, has a `description` > 10 chars, a non-empty body, and
  uses `{{args}}` rather than `$ARGUMENTS` (15 skills, 0 violations).
- **Script/module references:** Python references to `tools/`, `scripts/`,
  `bin/`, or `.agents/` inside always-on files and canonical skills resolve on
  disk; globs and `<placeholder>` tokens are skipped (38 refs, 0 violations).
- **Hooks schema:** validates `.agents/hooks.json` command-hook structure when
  present (currently absent in this repo; hooks live in `.agents/settings.json`).

Tests live in `tools/__tests__/test_validate_harness.py` (run by `make test-py`).

## Mutation testing (NON-BLOCKING scaffold)

`make mutate-js` (StrykerJS, `stryker.config.mjs`) and `make mutate-py`
(mutmut, `[tool.mutmut]` in `pyproject.toml`) are **informational only** —
deliberately not wired into `make precommit`, and the weekly
`.github/workflows/mutation.yml` runs them `continue-on-error`. Mutation
scores are signal for humans, not thresholds.

- **JS scope:** `adblock/picker.js` only (small, 100% statement
  coverage), incremental mode. Day-one smoke: 146 mutants, 61 killed, 85
  survived, score **41.78%** in ~9 s. Widen `mutate` one file at a time.
- **Python scope:** the three `test-py` source packages, `*/__tests__/*`
  excluded via `do_not_mutate` (mutmut otherwise mutates the test files
  themselves — day one that produced 1602 mutants with hundreds of noise
  "survived" results in `test_ebpf`). Source-only smoke: 1012 mutants, 292
  killed, 575 survived, 143 no-tests, 2 timeouts (~25 s).
- **mutmut vs. `os.getcwd` mocks:** 8 retriever tests patch `os.getcwd` on the
  shared os module; mutmut 3.6.0's `record_trampoline_hit` resolves its
  relative `source_paths` against that mocked cwd
  (`Path("retriever").resolve(strict=True)` → `FileNotFoundError`), crashing
  baseline stats collection. They are excluded via the `-k` filter in
  `pytest_add_cli_args` (they still run in `make test-py`).
- **Artifacts** (`.stryker-tmp/`, `reports/`, `mutants/`, `.mutmut-cache/`)
  are git- and prettier-ignored; delete them freely, they regenerate.
- `mutmut` is pinned in `requirements-dev.txt`, so it is also present in the
  `Dockerfile.precommit` image (installed, never run by the gate).

## Jules retirement note

- **Cutoff:** Jules sessions could finish through 2026-11-11; the product is
  read-only until it winds down on 2026-12-31.
- **Final Jules-era revision:** `990e3d6` — the last commit whose tree still
  contains `.jules/` personas (`architect`, `bolt`, `janitor`, `testpilot`, `typist`).
  Recover any of them with `git show 990e3d6:<path>`.
- **Replacement workflow:** interactive agents (Antigravity, Claude Code, Kimi, Cursor)
  per `AGENTS.md` and the shared skills in `.agents/skills/`. No persona was
  ported; recreate one only for a concrete recurring workflow.
- **Drain state at cleanup:** no open pull requests (`gh pr list --state open`
  returned none on 2026-11-12).
- **Knowledge migrated:** Stack realities, performance anti-patterns, and
  dead-code reference search discipline migrated to `AGENTS.md` and `docs/`;
  remaining persona content (dated incidents, routine mechanics) stays in Git history.
- **Retained tooling:** `tools/check_bot_pr_hygiene.py` (`make bot-pr-check` in CI),
  `tools/prior_prs.py`, `tools/gate_guard.py`, and
  `tools/check_thinking_comments.py`. The `bot-pr-rescue` skill was retired on
  2026-11-19 (no open PRs); its Dependabot and PR-title tips moved to
  `gh-action-rescue`.
