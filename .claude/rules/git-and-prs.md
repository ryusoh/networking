---
paths:
  - '.github/**'
  - 'docs/**'
  - '.agents/**'
---

# Commits, PRs, Docs & Skills Rules

- **PR scope & commits:** Branch off `main` for PRs (push to `main` only when directed). Keep one concern and one subproject per PR with a real diff (`ci.yml` rejects empty PRs). Stage by name (`git add <file>`), confirm `git show --stat HEAD`, and amend or squash on revisions. Keep command logs out of git (delete or write under gitignored `coverage/`). `make bot-pr-check` (`tools/check_bot_pr_hygiene.py`) enforces real commits, append-only test diffs, stray-artifact hygiene, and complexity-ratchet integrity on bot-authored commits.
- **Conventional Commits:** `type(scope): summary` with `type` in `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `chore`, `build`, `ci`; lower-case scope (`adblock`, `nas_proxy`, `retriever`, `vps_kernel_proxy`, `nas_tools`, `types`, `deps`); imperative lower-case summary `<= 72` chars, no trailing period or emoji; body wrapped at ~72 cols. Keep PR title and single-commit message compliant.
- **PR body & visual/hardware claims:** Include **What & why** (1–2 sentences), **Subproject**, **Verification** (exact commands and pasted output), and **Live/hardware?** ("fully covered by tests" or "needs human/hardware review (draft)"). Unit tests do not verify live Chrome rendering or real hardware — open Chrome/hardware-only PRs as **draft**.
- **CI workflows & formatter scope:** Before bumping a workflow `uses:` major tag, verify it via `gh api repos/<owner>/<repo>/git/refs/tags/v<N>`. `make fmt-check` (`prettier --check .`) scans the whole tree — add new generated/reporter output dirs to `.prettierignore`.
- **Docs hygiene:** `docs/` prose uses lower-kebab-case filenames (`tools/__tests__/test_docs_naming.py`, `make docs-check` via `tools/doc_structure.py`). `make md-box-check` (`tools/check_md_boxes.py`) and `make md-latex-check` (`tools/check_md_latex.py`) validate Markdown formatting.
- **Skills & sync:** `.agents/skills/<name>/SKILL.md` is canonical (`name` + discriminative `description` frontmatter; omit `---` horizontal rules in skill bodies so `tools/sync_commands.py` parses cleanly). `.claude/skills` symlinks to `../.agents/skills`; `python3 tools/sync_commands.py` regenerates `.claude/commands/`, `.claude/rules/`, and `.claude/settings.json` (`make sync-check` gates freshness and runs `tools/validate_harness.py`). Validated by `tools/__tests__/test_skills.py`, `tools/__tests__/test_doc_tool_references.py`, and `tools/__tests__/test_validate_harness.py`.
