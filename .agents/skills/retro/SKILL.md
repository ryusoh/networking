---
name: retro
description: Retrospective — turn this session's friction into durable repo improvements (the compounding loop)
argument-hint: "[optional focus area, e.g. 'test setup' or 'ad-blocker rules']"
---

# Retrospective

You just finished a task. Run a **compounding-loop retrospective** so the next
task in this repo is closer to one-shot. Be honest and concrete, and prefer
patching the repo over re-explaining things in chat.

## When to run

An explicit `/retro` runs the full workflow below, even without a focus area.
For automatic runs, review only the task just completed, once, before final
handoff. In shared work, workers pass evidence to the coordinator, who runs
the review.

- For minor friction, check the relevant guidance or tool first. If it
  already covers the issue, stop silently.
- For user corrections, repeated failures, avoidable investigation or missing
  knowledge, apply the steps below to that issue. Prioritize a regression
  check for repeat bugs.
- Evaluate the evidence in step 7 before editing. With inconclusive evidence,
  leave the repo unchanged and omit the empty report. Keep unrelated fixes
  out of the task diff and flag actionable follow-ups separately.
- Respect read-only tasks and approval boundaries. Report any changes and
  checks with the task result. A retro never triggers another retro.

## Full workflow

1. **Diagnose the friction.** Look back over this session and name the specific
   things that cost tokens or back-and-forth: wrong guesses, missing context,
   repeated verification, commands you had to discover, or edits that missed
   the target. Quote concrete moments rather than generalizing. If `{{args}}`
   is non-empty, focus there.

2. **Map each friction point to a failure lens and durable artifact.** First
   separate the lens so you fix the right layer:
   - **`INV` (procedure / mechanics):** tool errors, retries, verification,
     scripts, hooks, or output paths → fix in `Makefile`, `tools/`, or a
     lint/CI gate.
   - **`DOM` (practitioner knowledge):** artifact contracts, subproject
     constraints, required consistency checks, or decision rules → fix in
     `docs/` or the relevant domain skill (`add-extension`, `research-agent`,
     `anki`, etc.).

   Then pick the artifact that would have prevented it:
   - `AGENTS.md` for repo conventions, gotchas, commands, layout, and
     per-subproject notes (`adblock`, `nas_proxy`, `retriever`, `vps_*`, etc.).
   - `.agents/skills/<name>/SKILL.md` for reusable multi-step workflows
     (regenerate `.claude/commands/` via `python3 tools/sync_commands.py`).
   - `docs/<topic>.md` (lower-kebab-case) for domain/architecture knowledge.
   - `Makefile` targets, lint/type gates, test fixtures, or `jest.setup.js` for
     repeated checks and scaffolding.

3. **Check what already exists first.** Read the relevant `AGENTS.md` section,
   `Makefile`, `docs/`, `package.json`, and skills before adding anything so
   you patch real gaps instead of duplicating. Repo knowledge belongs in
   version-controlled files rather than chat or memory.

4. **Implement the safe, high-leverage fixes now.** Knowledge capture, scoped
   commands, deduplication, and tests/gates are usually safe to apply directly.
   Promote standards up the ratchet: prose → checklist → lint/type rule →
   CI-blocking check — a gate makes the prose redundant, so shrink the prose
   when you add one.

5. **Ask before anything heavy or hard to reverse** — new dependencies, CI
   changes, directory restructures, or anything outward-facing.

6. **Verify and report.** Run the relevant checks (`npx prettier --check`,
   `make lint`, `make sync-check`, `make test` / `make test-py` as applicable)
   and summarize what changed, where the knowledge lives, and what remains for
   the user to decide. Leave committing to the user.

7. **Distill the session into a skill delta (ACE step).** Separate _what each
   edit did_ from _what generalizes_:
   - Tag each harness/workflow edit tried this session with a causal verdict:
     `helped`, `hurt`, `no observed effect`, or `confounded`. Prefer
     `confounded` whenever multiple edits changed together or a single run is
     all that stands behind the difference — never invent attribution.
   - Emit at most **one** transferable lesson, and only if non-`confounded`
     evidence supports it (otherwise write `NO_ENTRY`):
     - `cue`: the reusable shape of situation that triggers it (not this task's
       facts)
     - `lesson`: the checkable operation, naming the component it updates
     - `evidence`: the observed edit/execution contrast
     - `confidence`: `high` | `medium` | `low`
   - Keep one-off subproject facts or debugging incident details out of durable
     skills and rules — they are wrong anchors for future tasks.
   - Edit the existing `.agents/skills/*/SKILL.md` or `AGENTS.md` it belongs to
     rather than spawning a near-duplicate skill. Every line in an auto-loaded
     file is paid for in every session (checked by `tools/validate_harness.py`
     in `make sync-check`), so a line earns its place only if it is a
     repo/environment fact a capable model cannot infer, a user preference, or
     cheaper than rediscovery. Write it as the fact or goal ("`jest` stays
     pinned to v29"), rather than a new prohibition or an incident story (dates
     and PR numbers belong in commit messages and docs). When the section you
     touch already covers the point, merge or replace instead of appending. Run
     `python3 tools/sync_commands.py` and `make sync-check` after any skill
     edit.

Guiding test: _a correction given today should be impossible to need next
month_ — because it now lives in the repo, not in this conversation.
