# Autonomous Anki Flashcard Pipeline (`tools/research/`)

Canonical architecture spec for turning `research/` courseware into high-density,
bilingual Anki notes in the `金融` deck.

This spec describes the pipeline **as implemented**. Where a component is legacy,
effectively inert, or enforced more loosely than the prose contract suggests, that
status is stated explicitly.

This pipeline consumes the same `research/` chunk manifest and line-anchored
citation format produced by the Research & Curriculum Agent. See
`research-agent-spec.md` for the parsing, indexing, scene assembly, and
citation-verification machinery that sit upstream of card generation.

## 1. Core principle: LLM authors, code gates

Deterministic code **never writes card prose**. The pipeline does four things:

1. **Retrieve** unvisited, high-quality chunks.
2. **Validate** candidate cards before they reach Anki.
3. **Track** state in `research/.anki_coverage.json`.
4. **Import** reviewed cards via AnkiConnect. If no cards JSONL exists, `--import`
   falls back to _reading_ the legacy TSV package (`anki_import.txt` +
   `anki_import.chunks.json`); writing TSV happens only in the `--front/--back`
   path when AnkiConnect is unreachable.

The creative step — turning a chunk into a question/answer — is performed by the
LLM agent that reads `research/anki_candidates.jsonl` and writes
`research/anki_cards.jsonl`.

## 2. CLI workflow

```text
python3 tools/research/anki_generator.py --count 5 --deck "金融"
    ↓  research/anki_candidates.jsonl
LLM authors cards
    ↓  research/anki_cards.jsonl
python3 tools/research/anki_card_validator.py research/anki_cards.jsonl
    ↓
./venv/bin/python tools/research/anki_density_gate.py --cards research/anki_cards.jsonl
    ↓  research/anki_density_verdicts.jsonl
python3 tools/research/anki_generator.py --import --deck "金融"
    ↓
python3 tools/research/anki_import_verifier.py
```

Candidate selection is the default verb-less path (`--count`); a literal
`--candidates` flag also exists and behaves identically.

Bad candidates should be rejected instead of turned into bad cards:

```bash
python3 tools/research/anki_generator.py \
  --reject-chunk <chunk_id> \
  --reason title-slide
```

`--reason` is one of:
`title-slide | metadata-dump | author-block | diagram | ocr-fragment |
date-stamp | outline | qa-mismatch | duplicate | other`.

Additional verbs and options beyond the core workflow:

- `--status` — progress report plus a rolling approve rate over the last 100
  review-log entries.
- `--update` — update previously imported notes in place from
  `research/anki_cards.jsonl` (including explicit `note_id` Basic-note
  refinement), validator-gated.
- `--supersede-notes NOTE_ID [NOTE_ID ...]` — suspend the given notes' cards
  and append the `superseded` tag to falsified legacy notes.
- `--auto-launch` — works across `--import`, `--update`, `--supersede-notes`,
  and `--front/--back`: opens `Anki.app` (`open -a Anki`) and polls until
  AnkiConnect responds. Local AnkiConnect HTTP calls use `urlopen_ankiconnect`
  with an empty `ProxyHandler` so `127.0.0.1` bypasses macOS system proxies.
- `--force` — with `--import` / `--update`, override the validator gate (see §9).
- `--tsv` — deprecated no-op for generation; still triggers TSV fallback in
  `--front/--back`.
- **Density gate & retention companion CLIs:**
  `./venv/bin/python tools/research/anki_density_gate.py --mode {auto,live,staged}`
  defaults to `auto` (tries AnkiConnect first, falls back to staged exports),
  and `PYTHONPATH=. python3 tools/research/anki_retention.py --deck "金融"`
  (`AnkiRetentionBridge`) surfaces high-PageRank retention gaps and stable hubs
  with automatic offline fallback to staged exports when AnkiConnect is closed.

**Verifier status:** `anki_import_verifier.py` is currently **a no-op in
practice**. It verifies chunks in `pending_import` status against the local
`collection.anki2` (read via a temporary SQLite copy, not AnkiConnect), but
`--import` writes `imported` directly and no production code path sets
`pending_import`, so the verifier prints "No pending imports to verify." It also
rewrites `.anki_coverage.json` directly, an exception to the single-writer rule
in §4.

## 3. File artifacts

| Path                                   | Purpose                                                                                                   | Written by                      |
| :------------------------------------- | :-------------------------------------------------------------------------------------------------------- | :------------------------------ |
| `research/anki_candidates.jsonl`       | Selected chunks with `chunk_id`, `file_path`, `heading`, `start_line`, `end_line`, `content`, `citation`  | `--candidates`                  |
| `research/anki_cards.jsonl`            | Agent-authored cards: `{chunk_id, front, back, tags, citation}`                                           | LLM agent                       |
| `research/anki_density_verdicts.jsonl` | Density gate verdicts: `{chunk_id, density, threshold, decision, consolidation_group?, enrich_context?}`  | `anki_density_gate.py`          |
| `research/.anki_density_baseline.json` | Git-tracked deck baseline metrics and domain lexicon (keyed by `METRIC_VERSION`)                        | `anki_density_baseline.py`      |
| `research/anki_review.jsonl`           | Append-only audit log: `{ts, chunk_id, verdict, reason?, note_id?}`                                       | `--reject-chunk`, `--import`    |
| `research/.anki_coverage.json`         | Coverage state (see §4 for writers)                                                                       | CLI verbs + import verifier     |
| `research/anki_import.txt`             | Legacy TSV package (fallback)                                                                             | `--front/--back` or legacy path |

All JSONL files above are ignored by `.gitignore`.

Artifact roles (one per file; planning reads canonical state, derived views
and audit snapshots explain decisions but never override their sources):

- `research/.anki_coverage.json` — canonical_state (single writer:
  `CoverageTracker`; the import-verifier rewrite in §4 is a documented
  exception)
- `research/.anki_density_baseline.json` — canonical_state (preregistered
  baseline, written only by `anki_density_baseline.py`)
- `research/anki_cards.jsonl` — canonical_state for the batch under review
  (writer: the LLM agent)
- `research/anki_density_verdicts.jsonl` — validation_signal
- `research/anki_candidates.jsonl` — derived_view (rebuildable via
  `--candidates`; never edit by hand)
- `research/anki_review.jsonl` — audit_snapshot (append-only)
- `research/anki_import.txt` + `research/anki_import.chunks.json` —
  partial_output (legacy; stale, nothing regenerates them)

Notes:

- The card loader requires only `chunk_id`, `front`, and `back` (tags are
  normalized/defaulted). `citation` is not required by the loader, but the
  validator enforces a final `源码与文档引用 (Source Citation):` section with
  properly formatted `file://` line-anchored links.
- `research/anki_import.chunks.json` is a **stale artifact**: its writer was
  removed in the pipeline rework. It is only _read_ by the legacy TSV fallback
  path; nothing regenerates it. Do not rely on its contents being current.

## 4. Coverage state machine

`CoverageTracker` in `tools/research/anki_generator.py` is the primary writer of
`research/.anki_coverage.json`. The one exception is `anki_import_verifier.py`,
which rewrites the file directly when transitioning `pending_import → imported`
(see §2 — currently inert, since nothing sets `pending_import`).

```text
unvisited
    ↓ --candidates
candidate
    ↓ --import
imported   (stores note_id, front_hash, front_html)
    ↑
    ↓ --reject-chunk --reason
skipped_low_quality
```

Statuses present in the schema: `candidate`, `pending_import`, `imported`,
`skipped_low_quality`, and `generated` (a legacy status from the pre-rework
pipeline; ~85 chunks on disk still carry it). `pending_import` exists in the
schema and in the selection lockout below, but is **never set by current
production code** — only tests use it.

`--candidates` refuses to run while any chunks are in `candidate` or
`pending_import` status. Resolve the current batch before starting a new one.

**Never hand-edit `research/.anki_coverage.json`.** Use CLI verbs only, just as
you never run raw SQLite writes against `collection.anki2`.

## 5. Selection and ranking

`CoverageTracker.select_unvisited_chunks` performs:

1. Skip visited chunks (any terminal status).
2. Run `is_high_quality_chunk` to filter outlines, TOC dots, logistics,
   date-stamped metadata, figure captions, and low-density fragments.
   Skipped chunks are recorded as `skipped_low_quality`.
3. Compute a reject rate per course directory from `anki_review.jsonl`.
   Sources with a higher historical reject rate are ranked later.
4. Sort by `(reject_rate, -priority)`, where `priority` combines directory
   weighting and an optional `AnkiGraphBridge` PageRank score.

Directory weighting currently prefers `01-slides`, `00-materials`, and review
folders (`+10`), gives `01-readings`/`lecture-notes` a smaller boost (`+5`), and
penalizes homework and lab directories (`−10`).

The quality filter also rejects some categories not enumerated above: ROT-1 /
Caesar-shifted PDF artifacts, bibliography sections, junk file paths, and
PPT/presenter metadata. Selection-time dedup additionally drops duplicate
headings within the batch itself.

## 6. Deduplication

Two layers prevent duplicate cards:

1. **Selection-time title dedup.** `filter_duplicate_chunks` checks existing
   Front titles against a temporary copy of `collection.anki2` and via
   AnkiConnect `findNotes`. Caveats: the `findNotes` query is full-text within
   the deck (not restricted to the Front field), and matching compares the
   chunk's Markdown heading against note fronts.
2. **Import-time content-hash dedup.** On `--import`, a SHA-1 hash of the
   normalized front text is compared against `front_hash` values already stored
   in coverage. Matching cards are silently dropped before validation and
   before `addNotes` is called.

## 7. Graph bridge (`AnkiGraphBridge`)

`tools/research/anki_graph_bridge.py` reads `graph/graph_data.json` from the
sibling Anki repo and filters nodes strictly to the target deck (`金融`). It
provides:

- `score_chunk_pagerank(chunk)`: aggregate PageRank of hub labels matching the
  chunk text, used during candidate ranking.
- `get_related_hubs(text, domain_prefix=None)`: top-N matching concept labels
  (supports both English terms and CJK concept titles via `CJK_RUN_RE` with
  `CJK_MIN_RUN = 2` and CJK bigrams).
- `get_neighbor_hubs(guids, top_n=5)`: 1-hop neighbor hub lookup for existing
  note GUIDs.

If `domain_prefix` is supplied (e.g. `cs231`), only hubs whose node carries a
matching `course` field or whose label starts with the prefix are returned. The
production graph does not currently include per-node course metadata, so the
same-domain filter returns empty and ranking falls back to directory weighting.
Adding a `course` field to graph nodes will re-enable cross-course PageRank
filtering without code changes.

Notes:

- `ANKI_REPO_ROOT` defaults to `Path.home() / "dev" / "anki"` and can be
  overridden via the `ANKI_REPO_ROOT` environment variable.
- The bridge is strictly read-only and matches concepts using a term/CJK index
  plus post-filtering.

## 8. Card format contract

Cards are Chinese-primary bilingual HTML with English technical terminology.
The authoring conventions below are enforced **only partially** by the
validator — see §9 for exactly which rules are mechanical.

- **Front:** bilingual title + concrete question, e.g.
  `<strong>中文概念 (English Term)</strong>: 具体问题？` or
  `<strong>English Term</strong>: 中文具体问题？`. Machine-enforced constraint:
  front English is limited to acronyms and single-token standard names —
  multi-word English glosses in the front are **rejected** (acronym expansions
  like `WSN (Wireless Sensor Network)` are exempt). The `<strong>` wrapper and
  bilingual title themselves are conventions, not machine checks.
- **Back:** dense sections introduced by `<b>section name:</b>` or
  `<strong>section name:</strong>` headers (the `(English Term)` suffix in the
  header is a convention, not enforced). The validator requires **at least 2**
  section headers — the "3 dense sections" figure is an authoring target, not
  the gate. English technical terms may be inlined in `<b>`/`<strong>`, but the
  validator **caps** non-acronym English parenthetical annotations at 2 per
  back — write the body in Chinese and annotate only terms a domain reader
  would not already know.
- **Translation scope:** annotate domain terminology only. Do not translate
  ordinary English words (`decades`, `invention or discovery`, `qualitative`,
  `trivial`, etc.). There is no named-word blocklist; the annotation cap above
  is the mechanism that discourages this. Expand every acronym on first use
  (e.g. `NITRD (Networking and Information Technology Research and
Development)`) — this one **is** machine-enforced.
- **Citation:** a final `源码与文档引用 (Source Citation):` section with the
  line-anchored Markdown link. The validator now enforces the presence of this
  section and the format of its `file://` line-anchored links; `--import` still
  does not strip or require `citation` in the raw JSONL loader.
- **External sources (optional):** cards enriched via web search may carry an
  `external_sources` list in the JSONL — objects with `url`, `retrieved` (ISO
  date), and `claim` (the exact claim the source supports). The validator
  shape-checks it when present (§9); absence is not an error.

The validator enforces the mechanical subset of these rules; `--import` refuses
violating cards unless `--force`.

## 9. Validator (`anki_card_validator.py`)

The validator is a hard gate. The enforcement lives in the generator's
`--import` path: it runs the validator over the batch and refuses to import
while issues exist (unless `--force`). The validator's own CLI is advisory —
it reports issues and exits non-zero but blocks nothing by itself. Detectors:

- Control characters / PDF extraction artifacts.
- Slide titles / page numbers in the front.
- ASCII diagrams / tables / router-ID lists in the back.
- Generic topic labels without a concrete question.
- OCR fragments (`limi e`, `q frequent`).
- Paper metadata dumps (ACM categories, `1. INTRODUCTION`).
- Author/affiliation blocks.
- Date stamps.
- Generator fallback template front
  (`【X】的核心技术机制、计算公式与工程应用是什么？`).
- Question/answer mismatch — **removed**. The validator previously ran a single
  hardcoded heuristic for one known-bad card; that detector has been deleted.
  Catch mismatches during the required human review step, not via an automated
  gate.
- Duplicate titles within the batch.
- Missing or malformed final `源码与文档引用 (Source Citation):` section (must
  contain at least one `file://` line-anchored Markdown link).
- Multi-word English glosses in the front (banned, per §8).
- Fewer than 2 structured section headers in the back.
- More than 2 non-acronym English parenthetical annotations in the back.
- Acronyms used but never expanded or explained (both `ACR (Expansion)` and
  `Expansion (ACR)` orders recognized).
- Tags outside the canonical vocabulary (`CANONICAL_TAGS`); known aliases and
  separator variants are canonicalized by the importer, invented tags are
  rejected.

## 10. Custom one-off cards

The `--front` and `--back` flags remain for ad-hoc ingestion:

```bash
python3 tools/research/anki_generator.py \
  --front "<strong>中文概念 (English Term)</strong>: 具体问题？" \
  --back "<div><b>核心机制 (Core Mechanism):</b></div><div>解释…</div><div><b>源码与文档引用 (Source Citation):</b> [path#L1-L5](file://...)</div>" \
  --deck "金融" --tags "research cs234"
```

Both flags are required together. Tags are canonicalized against the validator's
vocabulary (unknown tags are dropped with a warning). This path tries
AnkiConnect first and falls back to writing the legacy TSV package when
AnkiConnect is unreachable; it does **not** touch coverage tracking.

## 11. Verification

The pipeline is gated by `make precommit`:

```bash
make precommit
```

This runs prettier, ESLint, dependency-cruiser, Python xenon, Jest, pytest,
thinking-check, C smoke tests, and `make sync-check`.

## 12. Known limitations and open questions

These items were carried over from the implementation-status audit that
preceded this spec. They remain true but are not blockers:

- **AnkiConnect behaviors are verified statically only.** `addNotes`,
  `findNotes`, model-name resolution, and the verifier's SQLite reads were
  traced in code but not exercised against a live Anki instance.
- **`~/dev/anki/graph/graph_data.json` presence and schema were not checked.**
  The `AnkiGraphBridge` path was verified in source only; the sibling repo and
  its graph file were not inspected.
- **`research/anki_import.chunks.json` staleness is inferred.** Its writer was
  removed during the pipeline rework and nothing regenerates it, but the exact
  commit that removed the writer was not bisected.
