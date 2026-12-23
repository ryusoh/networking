import { readFileSync } from 'node:fs';
import { compare } from './compare.mjs';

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
  return {
    pass: comparisons.every((pair) => pair.pass),
    runs: runs.map(({ date, browser, repos }, i) => ({ file: files[i], date, browser, repos })),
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
