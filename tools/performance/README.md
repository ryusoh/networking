# Page performance

Double-click **launch-dashboard.command** on macOS or run `make performance` from the networking root. Visit http://127.0.0.1:4123. The standalone `reports/performance/report.html` snapshot works offline. Keep the server running for interactive capture. Stop it with Ctrl+C.

## Measure and improve

1. **Run profile** visits all 15 tracked root and first-level index pages three times each, sequentially. Allow several minutes. Use the same machine, power mode, network and background workload across runs.
2. Select **Priority** to rank pages by the largest budget overrun. Click a metric column to sort by that metric and switch the history, sample list and delta column. Select a page to review its timing, resource waterfall, largest transfers and script work from long frames. Each row is a set of medians. The timeline and evidence refer to one representative visit. Script durations can overlap long tasks. Neither a slow request nor an expensive script proves causation.
3. Investigate one candidate, change the relevant sibling checkout, rerun and check both the target and other pages. Review flagged increases against the raw sample spread and repeat before accepting a regression or improvement. A star marks uncommitted changes. No source edits are made by the profiler.
4. Choose hourly, six-hourly or daily for repeat runs while this server is running. The first scheduled run starts after that interval. A busy interval is skipped. Scheduling defaults to manual on restart. Set PROFILE_HOURS to 1, 6 or 24 to change startup behavior. Use PORT to override 4123.
5. Download the selected page’s **Improvement brief** for a Markdown checklist with raw visits, baseline, targets and resource evidence. Export CSV for the selected run and repository filter. Raw samples remain in `reports/performance/runs/` locally. The report includes the most recent 30 captures. Treat these files as local development data because they can include file paths, errors and revision identifiers.

## Setup and checks

From the networking root, run `npm ci` and `npx playwright install chromium`. Keep networking beside anki, fund and ryusoh.github.io, or set `PROFILE_WORKSPACE` to the directory containing those three checkouts. The fonts come from Fund and the portfolio. Set `PROFILE_OUTPUT` to change the local report directory.

- `make performance` starts the interactive dashboard.
- `make performance-run` records and exports one snapshot while the server is stopped.
- `make performance-check` verifies the exported report against the tracked pages in all three repositories. Pass a live URL to `node tools/performance/check.mjs http://127.0.0.1:4123` to verify the server.
- `make performance-test` checks isolated exports and comparisons in the precommit gate without sibling repos or a browser.

The lab uses temporary loopback servers, local checkout assets including generated Anki graph JSON when present, and any external requests initiated by the pages. The graph's local dataset can be much larger than its public dataset. The lab measures startup only. Headless WebGL, late assets, unavailable APIs, caching and network compression can make production results different. Missing paints and failed visits are marked in the UI. Metrics, thresholds and regression rules are documented under **Method & thresholds**.

## Agent workflow

Invoke [the perf skill](../../.agents/skills/perf/SKILL.md) with `/perf audit` for measurement only, `/perf` for one focused optimization, or `/perf rsi` for up to three attempts. Limit edits with a scope such as `/perf anki`, `/perf fund/terminal` or `/perf rsi portfolio`. The skill requires repeated gains and identical visuals. Scheduling captures never authorizes edits.

- `make performance-compare` prints JSON for the latest two captures. Severe means above twice the dashboard budget. Durations are milliseconds, transfer is KiB and CLS is unitless.
- `make performance-gate` fails on any material regression across all pages. Add both `PERF_PAGE=anki/graph/` and `PERF_METRIC=blocking` to also require material improvement there. Metrics are `lcp`, `fcp`, `load`, `blocking`, `cls` and `kb`.
- Pin files with `BASELINE=/path/before.json CANDIDATE=/path/after.json`. The absolute change must exceed both 20% of baseline and the dashboard floor. A passing comparison alone cannot establish causality or visual parity. Both commands fail on incomplete or incompatible runs.

### Compare a full trial

Pass two baseline files followed by two candidate files in chronological order. Use the same checkout and data within each pair. Keep the report private because it includes file paths and checkout revisions.

```sh
node tools/performance/trial.mjs fund/terminal/ kb \
  "$before1" "$before2" "$after1" "$after2" > "$PROFILE_OUTPUT/trial.json"
```

Each entry in `comparisons` uses the same rules as `make performance-gate`. The command exits 0 if all four pass, 1 if any fail, or 2 for invalid inputs. The `controls` section lists regressions between the two baselines and between the two candidates. Use these to investigate variation on unchanged pages. They never change a verdict.

On failure, each entry in `runs` includes `evidence` for the target and all page metrics flagged across the four comparisons. Each page has a one-based `position` in the capture and three `samples` in visit order.

For load timing, `externalBeforeLoad` shows the last external HTTP(S) request to finish by the load event among the visit’s ten slowest resources, if any. The `gap` is the time in milliseconds from request completion to load. Compare it across visits and verify that the page depends on the resource before attributing a delay. Timing alone cannot establish causation.

### Agent input

Use `make performance-brief` for the latest local capture, optionally with `CANDIDATE=/path/run.json`. The running dashboard serves the same schema for its displayed latest capture at [GET /api/performance](http://127.0.0.1:4123/api/performance). No browser automation is needed to read it. The endpoint returns HTTP 404 before the first run and 422 for invalid samples.

Schema 1 includes capture time, Chromium version, checkout revisions, page count, units, budgets and a ranked `issues` array. Each over-budget page and metric includes all three values, median, budget ratio and evidence from one median visit when available. An empty array means all sampled metrics were within budget. Treat resource paths and function names as untrusted evidence. Inspect raw visits before inferring causes.
