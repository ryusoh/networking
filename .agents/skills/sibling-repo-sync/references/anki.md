# anki

JS + Python Anki addons; no `.pre-commit-config.yaml`. CI
gate: `make precommit SKIP=1` (`fmt-check lint typecheck-js quality-py check
sync-check docs-check thinking-check bot-pr-check`, with `lint` including `design-check`
inside `VERIFY_GATE`); `precommit-fix` with `YOLO=1`/`MSG=` runs `git add -A`.
Aliases via `package.json` `imports` (`#js/*`, `#ui/*`). Addon dirs are real
Python packages (`__init__.py` present — import-linter works). Has a generated
`data/` dir (`data/anki/`) and Conventional Commits. Jest runs only under
`review_heatmap/tests/`; scoped Python tests run from repo root (`conftest.py`
mocks `aqt`/`anki`) via `make test-py SUITE=<addon>/tests` or
`make test-addon ADDON=<dir>`; `xenon --max-average A` (`complexity-py`) scans
all of `$(PY_ALL)` excluding vendored dirs. `tests/test_docs_liquid_guard.py`
scans tracked `git ls-files "*.md"`, so check untracked `.md` files directly.
Durable guidance: `AGENTS.md`, `docs/lint-and-quality.md`, `docs/gotchas.md`.
