# Page performance

Double-click **Page Performance.command** on macOS or run `make performance` from the networking root. Visit http://127.0.0.1:4123. The standalone `reports/performance/report.html` snapshot works offline. Keep the server running for interactive capture. Stop it with Ctrl+C.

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
- `make performance-test` checks isolated exports in the precommit gate without sibling repos or a browser.

The lab uses temporary loopback servers, local checkout assets including generated Anki graph JSON when present, and any external requests initiated by the pages. The graph's local dataset can be much larger than its public dataset. The lab measures startup only. Headless WebGL, late assets, unavailable APIs, caching and network compression can make production results different. Missing paints and failed visits are marked in the UI. Metrics, thresholds and regression rules are documented under **Method & thresholds**.
