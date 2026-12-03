---
name: consolidate-docs
description: Audit and consolidate repo Markdown docs — extract concise living specs under docs/, archive point-in-time findings and action items to docs/research/, update cross-references and build ignores, and verify gates. Use when docs feel scattered, duplicated, or drifted from live code.
argument-hint: "[optional scope, e.g. 'nas' or 'all']"
---

# Consolidate Docs (`/consolidate-docs`)

Keep `docs/` crisp under a two-tier documentation structure:

- **`docs/` (top-level):** Lean living subsystem specs and runbooks (e.g.
  `gates.md`, `ci-gotchas.md`, `nas-strategy.md`) using lower-kebab-case
  filenames (`tools/__tests__/test_docs_naming.py`).
- **`docs/research/`:** Point-in-time investigation findings, superseded
  designs, and archived work-order history.

Optional scope from user: `{{args}}`.

## 1. Fast single-pass inventory

Run one in-memory Python scan over `git ls-files` instead of spawning per-file
`git grep` loops (keeps the audit `<1s`):

```bash
python3 -c '
import glob, os, subprocess
paths = sorted(glob.glob("docs/*.md") + glob.glob("docs/research/*.md"))
tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True).stdout.splitlines()
corpus = {}
for t in tracked:
    if t.endswith((".md", ".py", ".js", ".mjs", ".yml", ".yaml", ".json", "Makefile", ".prettierignore")):
        try:
            with open(t, errors="ignore") as f:
                corpus[t] = f.read()
        except OSError:
            pass
for p in paths:
    with open(p) as f:
        lines = f.readlines()
    title = next((l.strip() for l in lines if l.startswith("#")), "")
    meta = [l.strip() for l in lines[:18] if any(k in l.lower() for k in ["status", "superseded", "moved", "date:", "working doc", "findings", "executed", "in-progress", "canonical"])]
    bn = os.path.basename(p)
    refs = [t for t, txt in corpus.items() if t != p and bn in txt]
    print(f"{p:56} | {os.path.getsize(p)//1024:3d}KB | {len(refs):2d} refs | {title[:60]}")
    if meta:
        print(f"    META: {meta[0][:100]}")
'
```

If `{{args}}` narrows the scope, focus on the matching cluster; otherwise audit
all top-level `docs/*.md` files.

## 2. Classify into the two-tier architecture

1. **Keep at top-level `docs/`:** Focused living specs, CI/gate runbooks, and
   active in-progress plans.
2. **Extract / refresh a living spec:** When live behavior is split across
   research notes and implementation docs, write or update one concise canonical
   spec under `docs/` (`<topic>.md` in lower-kebab-case). **Always verify live
   CLI flags, scripts, targets, and paths directly against source code
   (`adblock/`, `nas_proxy/`, `retriever/`, `vps_kernel_proxy/`, `tools/`,
   `bin/`, `Makefile`)** rather than copying stale prose.
3. **Archive to `docs/research/`:** Point-in-time investigations, superseded
   designs, and completed action-item docs. Add a 2–3 line blockquote right
   below the `#` title linking to the canonical `../<spec>.md`.
4. **Retire (delete):** Completed scratchpads or obsolete wrappers once their
   durable facts live in a canonical spec or skill.

Present the classification table and confirm with the user before moving or
deleting files unless they already asked to execute directly.

## 3. Move, rewrite, and update every reference

- Use plain `mv` and `rm` (not `git mv` / `git rm`) when leaving changes unstaged
  for user review.
- Keep top-level `docs/*.md` filenames strictly lower-kebab-case
  (`tools/__tests__/test_docs_naming.py`).
- Grep repo-wide for every moved or deleted filename (`git grep -n -E '<pat>'`),
  explicitly checking `.prettierignore`, `Makefile`, `.github/workflows/`,
  `AGENTS.md`, `.agents/skills/*/SKILL.md`, active `docs/*.md`, and
  `tools/__tests__/test_doc_tool_references.py`.
- Note: unanchored `research/` in `.prettierignore` also ignores
  `.agents/skills/research/`.
- Run `python3 tools/sync_commands.py` after any edit under `.agents/skills/` so
  `.claude/commands/` stays fresh.

## 4. Format and verify gates

- Format **only** created/edited Markdown files (networking uses Prettier for
  Markdown and has no `markdownlint-cli2`):
  - `PY=/Users/lz/dev/.venv/bin/python3`
  - `"$PY" tools/check_md_boxes.py --fix <files>`
  - `"$PY" tools/check_md_latex.py --fix <files>` (keep inline `$...$` math
    outside `**bold**` spans)
  - `npx prettier --write <files>`
- Run targeted checks first:
  - `make sync-check`
  - `"$PY" -m pytest tools/__tests__/test_skills.py tools/__tests__/test_doc_tool_references.py tools/__tests__/test_docs_naming.py -q`
- Run the host verification gates solo:
  `PY=/Users/lz/dev/.venv/bin/python3 make lint thinking-check bot-pr-check type test test-py sync-check`
  (run `make precommit-docker` on macOS only when code or raw-socket tests
  require container parity; for docs/skill-only edits, skip the 10-minute
  container build unless requested and note it in the report).
- Check `git status --short` and list every added, modified, and deleted file
  before asking the user for commit acknowledgement.
