# ryusoh.github.io

JS-only static site (plain `<script>`, no ES
modules, no Python data pipeline); Python tooling lives under
`tools/sync_commands.py` + `tools/__tests__/` (pytest via
`/Users/lz/dev/.venv`, wired into a pre-push hook `pytest -q || [ $? -eq 5 ]`,
unwired in Makefile; mypy hook targets `^scripts/|^tests/python/` which
matches nothing). Default branch: **`master`**. CI gate: `make precommit-fix`
(runs `.pre-commit-config.yaml` hooks with `--hook-stage manual` while CI runs
`pre-commit`, so local hooks need `stages: [pre-commit, manual]`; also runs
`sync-check`, `bot-pr-check`, Jest+coverage, and `git add -u` — use
`make gate`, which includes `design-check`, while iterating or with dirty
trees; `.pre-commit-config.yaml` includes `design-md-lint` for `DESIGN.md`).
`lint-js` uses `--max-warnings=0`; prettier runs via
`./scripts/run-npx.sh prettier` (which closes stdin on `exec npx` unless a
stdin flag is passed to avoid `npm@12` PTY stalls). `package-lock.json` is
authoritative (`pnpm-lock.yaml` drifts out-of-band). Its `ship` skill is a
single `master` flow (`make check` + `make test`, asks before push). No
screenshot/smoke/serve targets.
