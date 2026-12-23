# fund

Static vanilla-JS/CSS dashboard + Python data pipeline;
Python tools live in `venv/bin/`. Default branch: **`main`**. CI gate:
`make precommit-fix` (runs `.pre-commit-config.yaml` hooks including eslint
`--max-warnings=0` and `design-md-lint` for `DESIGN.md`, plus JS/Python
tests; `make lint` includes `design-check`); `make verify` adds mypy, bandit,
and `sync-check` without the pre-commit hooks. 90% diff-coverage gate on
added executable lines. Commands sync via `scripts/sync_commands.py`.
