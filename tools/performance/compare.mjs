import { readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runsDir } from './paths.mjs';

export const budgets = { lcp: 2500, fcp: 1800, load: 3000, blocking: 200, cls: 0.1, kb: 2048 };
export const floors = { lcp: 100, fcp: 100, load: 150, blocking: 100, cls: 0.02, kb: 100 };
const metrics = Object.keys(budgets);

function summarize(run) {
  const pages = new Map();
  for (const { repo, path, samples } of run.pages) {
    const id = repo + path;
    if (!run.repos[repo] || !path.startsWith('/') || pages.has(id))
      throw Error('Invalid or duplicate page ' + id);
    if (
      samples.length !== 3 ||
      samples.some((s) => s.error || !Array.isArray(s.errors) || s.errors.length)
    )
      throw Error('Incomplete or failed visits for ' + id);
    const medians = {};
    for (const metric of metrics) {
      const values = samples.map((s) => s[metric]);
      if (values.some((v) => !Number.isFinite(v) || v < 0))
        throw Error('Invalid ' + metric + ' for ' + id);
      medians[metric] = values.sort((a, b) => a - b)[1];
    }
    pages.set(id, medians);
  }
  return pages;
}

export function brief(run) {
  if (!run?.pages?.length || !run.browser || !Number.isFinite(Date.parse(run.date)))
    throw Error('No valid capture available');
  const summary = summarize(run);
  const issues = [];
  for (const { repo, path, samples } of run.pages) {
    const page = repo + path;
    for (const metric of metrics) {
      const median = summary.get(page)[metric];
      const ratio = median / budgets[metric];
      if (ratio <= 1) continue;
      const visit = samples.find((s) => s[metric] === median);
      issues.push({
        page,
        metric,
        median,
        values: samples.map((s) => s[metric]),
        ratio,
        severe: ratio > 2,
        visit: samples.indexOf(visit) + 1,
        script: visit.scripts?.[0],
        largest: visit.large?.[0],
        slowest: visit.slow?.[0],
        element: visit.element
      });
    }
  }
  issues.sort((a, b) => b.ratio - a.ratio);
  return {
    schema: 1,
    date: run.date,
    browser: run.browser,
    repos: run.repos,
    pages: summary.size,
    units: { timing: 'ms', kb: 'KiB', cls: 'unitless' },
    budgets,
    issues
  };
}

export function compare(base, current, target) {
  if (
    !base.browser ||
    base.browser !== current.browser ||
    !(Date.parse(base.date) < Date.parse(current.date))
  )
    throw Error('Expected chronological runs from the same Chromium version');
  const from = summarize(base),
    to = summarize(current);
  if (!from.size || from.size !== to.size || [...from.keys()].some((id) => !to.has(id)))
    throw Error('Expected identical non-empty page sets');
  const results = [];
  for (const [page, values] of to) {
    for (const metric of metrics) {
      const before = from.get(page)[metric],
        after = values[metric];
      const delta = after - before;
      const threshold = Math.max(before * 0.2, floors[metric]);
      results.push({
        page,
        metric,
        before,
        after,
        delta,
        ratio: after / budgets[metric],
        change: delta > threshold ? 'regression' : delta < -threshold ? 'improvement' : 'stable'
      });
    }
  }
  results.sort((a, b) => b.ratio - a.ratio);
  const focus = target
    ? results.find((m) => m.page === target.page && m.metric === target.metric)
    : null;
  if (target && !focus) throw Error('Specify a valid PERF_PAGE and PERF_METRIC');
  const regressions = results.filter((m) => m.change === 'regression');
  const summary = (r) => ({ date: r.date, repos: r.repos });
  return {
    pass: !regressions.length && (!focus || focus.change === 'improvement'),
    baseline: summary(base),
    candidate: summary(current),
    browser: base.browser,
    focus,
    regressions,
    severe: results.filter((m) => m.ratio > 2),
    results
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  try {
    const { BASELINE, CANDIDATE, PERF_PAGE: page, PERF_METRIC: metric } = process.env;
    const briefOnly = process.argv.includes('--brief');
    const files =
      CANDIDATE && (briefOnly || BASELINE)
        ? []
        : readdirSync(runsDir)
            .filter((f) => f.endsWith('.json'))
            .sort();
    const load = (path, name) => {
      if (!path && !name) throw Error('Capture two runs or set BASELINE and CANDIDATE');
      return JSON.parse(readFileSync(path || resolve(runsDir, name), 'utf8'));
    };
    const candidate = load(CANDIDATE, files.at(-1));
    const result = briefOnly
      ? brief(candidate)
      : compare(load(BASELINE, files.at(-2)), candidate, page || metric ? { page, metric } : null);
    console.log(JSON.stringify(result, null, 2));
    if (process.argv.includes('--gate') && !result.pass) process.exitCode = 1;
  } catch (e) {
    console.log(JSON.stringify({ pass: false, error: e.message }));
    process.exitCode = 2;
  }
}
