import { readFileSync } from 'node:fs';
import { compare } from './compare.mjs';

function externalBeforeLoad({ load, slow }) {
  if (!Array.isArray(slow)) return;
  let last;
  for (const request of slow) {
    const { path, start, ms } = request ?? {};
    if (typeof path !== 'string' || !/^https?:\/\//i.test(path)) continue;
    if (!Number.isFinite(start) || !Number.isFinite(ms) || start < 0 || ms < 0) continue;
    const gap = load - start - ms;
    if (gap >= 0 && (!last || gap < last.gap)) last = { path, start, ms, gap };
  }
  return last;
}

function evidence(pages, metrics) {
  return pages.flatMap(({ repo, path, samples }, i) => {
    const page = repo + path;
    const names = metrics.get(page);
    if (!names) return [];
    const visits = samples.map((sample) => {
      const values = {};
      for (const name of names) values[name] = sample[name];
      if (names.has('load')) values.externalBeforeLoad = externalBeforeLoad(sample);
      return values;
    });
    return [{ page, position: i + 1, samples: visits }];
  });
}

function trial(page, metric, ...files) {
  if (!page || !metric || files.length !== 4)
    throw Error('Expected PAGE METRIC BASELINE_1 BASELINE_2 CANDIDATE_1 CANDIDATE_2');
  const runs = files.map((file) => JSON.parse(readFileSync(file, 'utf8')));
  const baselines = runs.slice(0, 2);
  const candidates = runs.slice(2);
  const controls = {
    baseline: compare(...baselines).regressions,
    candidate: compare(...candidates).regressions
  };
  const comparisons = baselines.flatMap((base) =>
    candidates.map((current) => {
      const { pass, focus, regressions } = compare(base, current, { page, metric });
      return { before: base.date, after: current.date, pass, focus, regressions };
    })
  );
  const pass = comparisons.every((pair) => pair.pass);
  const metrics = new Map([[page, new Set([metric])]]);
  for (const flag of comparisons.flatMap((pair) => pair.regressions)) {
    if (!metrics.has(flag.page)) metrics.set(flag.page, new Set());
    metrics.get(flag.page).add(flag.metric);
  }
  return {
    pass,
    runs: runs.map(({ date, browser, repos, pages }, i) => ({
      file: files[i],
      date,
      browser,
      repos,
      evidence: pass ? undefined : evidence(pages, metrics)
    })),
    controls,
    comparisons
  };
}

try {
  const report = trial(...process.argv.slice(2));
  console.log(JSON.stringify(report, null, 2));
  if (!report.pass) process.exitCode = 1;
} catch (error) {
  console.log(JSON.stringify({ pass: false, error: error.message }));
  process.exitCode = 2;
}
