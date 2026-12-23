import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { source } from './paths.mjs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { compare, brief } from './compare.mjs';

function run(day, blocking, load = 500) {
  const samples = Array.from({ length: 3 }, () => ({
    blocking,
    load,
    lcp: 500,
    fcp: 100,
    kb: 700,
    cls: 0,
    errors: []
  }));
  return {
    date: new Date(2026, 1, day).toISOString(),
    browser: '140',
    repos: { fund: 'abc' },
    pages: [{ repo: 'fund', path: '/', samples }]
  };
}
const target = { page: 'fund/', metric: 'blocking' };
test('severe queue and targeted improvement use medians, including outliers', () => {
  const base = run(1, 800),
    after = run(2, 450);
  after.pages[0].samples[1].blocking = 2000;
  const result = compare(base, after, target);
  assert.equal(result.pass, true);
  assert.deepEqual(
    result.severe.map((m) => [m.page, m.metric, m.before, m.after]),
    [['fund/', 'blocking', 800, 450]]
  );
  assert.equal(compare(base, run(2, 690), target).pass, false);
});
test('regressions on another page fail even if the target improves', () => {
  const base = run(1, 800),
    after = run(2, 300);
  for (const r of [base, after])
    r.pages.push({ ...run(1, 0, r === base ? 500 : 700).pages[0], path: '/terminal/' });
  const result = compare(base, after, target);
  assert.equal(result.pass, false);
  assert.equal(result.regressions[0].page, 'fund/terminal/');
});
test('reject invalid or incomplete evidence', () => {
  for (const mutate of [
    (r) => r.pages.pop(),
    (r) => r.pages.push(r.pages[0]),
    (r) => (r.browser = '141'),
    (r) => r.pages[0].samples.pop(),
    (r) => r.pages[0].samples[0].errors.push('404'),
    (r) => (r.pages[0].samples[0].cls = null),
    (r) => (r.pages[0].samples[1].error = 'timeout')
  ]) {
    const r = run(2, 500);
    mutate(r);
    assert.throws(() => compare(run(1, 600), r));
  }
  assert.throws(() => compare(run(1, 500), run(1, 300)));
  assert.throws(() => compare(run(1, 500), run(2, 300), { ...target, page: 'anki/' }));
});
test('require both absolute and relative regression thresholds', () => {
  assert.equal(compare(run(1, 100), run(2, 200)).pass, true);
  assert.equal(compare(run(1, 1000), run(2, 1200)).pass, true);
  assert.equal(compare(run(1, 1000), run(2, 1201)).pass, false);
});

test('agent brief reports ranked evidence from the median visit without raw history', () => {
  const data = run(2, 800);
  data.pages[0].samples[0].blocking = 5000;
  data.pages[0].samples[1].scripts = [{ path: '/js/chart.js', ms: 650, fn: 'render' }];
  const report = brief(data);
  assert.equal(report.pages, 1);
  assert.equal(report.issues.length, 1);
  const [issue] = report.issues;
  assert.equal(issue.ratio, 4);
  assert.equal(issue.severe, true);
  assert.deepEqual(issue.values, [5000, 800, 800]);
  assert.equal(issue.script.path, '/js/chart.js');
  assert.equal(brief(run(2, 0)).issues.length, 0);
  assert.throws(() => brief({ pages: [] }));
});

test('explicit candidate brief requires no local history', (t) => {
  const dir = mkdtempSync(resolve(tmpdir(), 'perf-brief-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const candidate = resolve(dir, 'saved.json');
  const data = run(1, 900);
  writeFileSync(candidate, JSON.stringify(data));
  const stdout = execFileSync(process.execPath, [resolve(source, 'compare.mjs'), '--brief'], {
    env: { ...process.env, BASELINE: '', CANDIDATE: candidate, PROFILE_OUTPUT: dir }
  });
  assert.deepEqual(JSON.parse(stdout), JSON.parse(JSON.stringify(brief(data))));
});

function trial(t, captures) {
  const dir = mkdtempSync(resolve(tmpdir(), 'perf-trial-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const files = captures.map((capture, i) => {
    const file = resolve(dir, i + '.json');
    writeFileSync(file, JSON.stringify(capture));
    return file;
  });
  const { status, stdout, stderr } = spawnSync(
    process.execPath,
    [resolve(source, 'trial.mjs'), target.page, target.metric, ...files],
    { encoding: 'utf8' }
  );
  assert.equal(stderr, '');
  return { status, report: JSON.parse(stdout) };
}

test('trial keeps all four verdicts even when a regression also appears between baselines', (t) => {
  const captures = [run(1, 800), run(2, 800), run(3, 300), run(4, 300)];
  for (const [i, capture] of captures.entries()) {
    capture.repos.anki = 'def';
    const page = run(1, 0, [500, 750, 500, 750][i]).pages[0];
    capture.pages.push({ ...page, repo: 'anki' });
  }
  const { status, report } = trial(t, captures);
  assert.equal(status, 1);
  assert.equal(report.pass, false);
  assert.equal(report.controls.baseline[0].page, 'anki/');
  assert.equal(report.controls.candidate[0].metric, 'load');
  const expected = captures.slice(0, 2).flatMap((before) =>
    captures.slice(2).map((after) => {
      const { pass, focus, regressions } = compare(before, after, target);
      return { before: before.date, after: after.date, pass, focus, regressions };
    })
  );
  assert.deepEqual(report.comparisons, expected);
  assert.equal(expected.filter((pair) => pair.pass).length, 3);
});

test('trial requires an improvement against both baselines and four ordered captures', (t) => {
  const captures = [run(1, 600), run(2, 900), run(3, 300), run(4, 300)];
  const { status, report } = trial(t, captures);
  assert.equal(status, 0);
  assert.equal(report.pass, true);
  assert.equal(report.controls.baseline.length, 1);
  assert.ok(report.runs.every((capture) => !('evidence' in capture)));
  assert.equal(trial(t, [...captures.slice(0, 3), run(4, 550)]).status, 1);
  assert.equal(trial(t, [...captures.slice(0, 3), captures[2]]).status, 2);
  assert.equal(trial(t, captures.slice(1)).status, 2);
});

test('failed trials show visit order and external timing without excusing a regression', (t) => {
  const captures = [run(1, 800), run(2, 800), run(3, 300), run(4, 300)];
  for (const capture of captures) {
    capture.pages.unshift({ ...run(1, 0).pages[0], path: '/other/' });
  }
  const { samples } = captures[3].pages[0];
  samples[0].load = 900;
  samples[0].slow = [null, { path: 'https://cdn.example/missing' }];
  samples[1].load = 800;
  samples[1].slow = [
    { path: 'https://cdn.example/late', start: 30, ms: 800 },
    { path: 'https://cdn.example/early', start: 10, ms: 750 },
    { path: 'https://cdn.example/module', start: 100, ms: 680 },
    { path: '/local', start: 300, ms: 490 }
  ];
  const { status, report } = trial(t, captures);
  assert.equal(status, 1);
  assert.equal(report.pass, false);
  assert.equal(report.comparisons.filter((pair) => !pair.pass).length, 2);
  for (const [i, { evidence }] of report.runs.entries()) {
    assert.deepEqual(
      evidence.map((p) => [p.page, p.position]),
      [
        ['fund/other/', 1],
        ['fund/', 2]
      ]
    );
    assert.deepEqual(
      evidence[0].samples.map((s) => s.load),
      i === 3 ? [900, 800, 500] : [500, 500, 500]
    );
  }
  const [other, focus] = report.runs[3].evidence;
  assert.deepEqual(other.samples[0], { load: 900 });
  assert.deepEqual(other.samples[1].externalBeforeLoad, {
    path: 'https://cdn.example/module',
    start: 100,
    ms: 680,
    gap: 20
  });
  assert.deepEqual(other.samples[2], { load: 500 });
  assert.deepEqual(focus.samples[0], { blocking: 300 });
});
