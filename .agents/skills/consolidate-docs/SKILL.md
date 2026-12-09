---
name: consolidate-docs
description: Audit and consolidate repo Markdown docs — keep lower-kebab-case living specs under docs/, archive point-in-time findings and action items to docs/research/, move docs with deterministic reference rewriting, enforce portable links, and verify gates. Use when docs feel scattered, duplicated, or drifted from live code.
argument-hint: "[optional scope, e.g. 'nas' or 'all']"
---

# Consolidate Docs (`/consolidate-docs`)

Keep `docs/` crisp under a two-tier documentation structure:

- **`docs/` (top-level):** Lean living subsystem specs and runbooks (e.g.
  `gates.md`, `ci-gotchas.md`, `nas-strategy.md`) using lower-kebab-case
  filenames (`tools/__tests__/test_docs_naming.py` and `make docs-check`).
- **`docs/research/`:** Point-in-time investigation findings, superseded
  designs, and archived work-order history.

Optional scope from user: `{{args}}`.

## 1. Audit the current structure

Run the deterministic gate before editing:

```bash
make docs-check
```

It validates the two-tier layout, lowercase kebab-case prose filenames,
repo-local Markdown links in living documentation, and portable citations
(machine-specific `file://` links are rejected outside code examples). If
`docs/README.md` exists, every top-level living doc must be linked there.
Historical `docs/research/` prose remains readable but is not treated as a live
link contract.

For content inventory, run one in-memory Python scan over `git ls-files`
instead of spawning per-file `git grep` loops:

```bash
python3 -c '
import glob, os, subprocess
paths = sorted(glob.glob("docs/**/*.md", recursive=True))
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
the complete docs tree.

## 2. Classify by lifetime and audience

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

## 3. Move with deterministic reference rewriting

Do not hand-edit references one file at a time. Preview each move, review the
reported files, then apply it:

```bash
PY=/Users/lz/dev/.venv/bin/python3
"$PY" tools/doc_structure.py move OLD_PATH NEW_PATH
"$PY" tools/doc_structure.py move OLD_PATH NEW_PATH --apply
```

Use repository-relative paths under `docs/` or `docs/research/`. The utility
moves without staging, rewrites tracked literal paths and relative Markdown
links, preserves external HTTP URLs and fragments, and refuses missing sources,
collisions, invalid names, and unsupported directories. For deletions, use
plain `rm`, preserve durable facts, then run `make docs-check` and inspect
every reported stale reference.

Keep top-level `docs/*.md` filenames strictly lower-kebab-case
(`tools/__tests__/test_docs_naming.py`). Note: unanchored `research/` in
`.prettierignore` also ignores `.agents/skills/research/`.

Run `python3 tools/sync_commands.py` after any edit under `.agents/skills/` so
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
  - `make docs-check`
  - `make sync-check`
  - `"$PY" -m pytest tools/__tests__/test_doc_structure.py tools/__tests__/test_skills.py tools/__tests__/test_doc_tool_references.py tools/__tests__/test_docs_naming.py -q`
- Run the host verification gates solo:
  `PY=/Users/lz/dev/.venv/bin/python3 make lint thinking-check bot-pr-check type test test-py sync-check`
  (run `make precommit-docker` on macOS only when code or raw-socket tests
  require container parity; for docs/skill-only edits, skip the 10-minute
  container build unless requested and note it in the report).
- Check `git status --short` and list every added, modified, and deleted file
  before asking the user for commit acknowledgement.
