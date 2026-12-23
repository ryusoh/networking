import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { resolve, dirname } from 'node:path';
import { execFileSync } from 'node:child_process';
import { source } from './paths.mjs';

test('export from a foreign working directory initializes storage and preserves the latest 30 runs', (t) => {
  const root = mkdtempSync(resolve(tmpdir(), 'page-profile-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const output = resolve(root, 'reports');
  for (const path of [
    'fund/assets/fonts/webfonts/JetBrainsMono-Regular.woff2',
    'ryusoh.github.io/assets/fonts/syne-latin.woff2'
  ]) {
    const file = resolve(root, path);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, 'test font');
  }
  function render() {
    execFileSync(process.execPath, [resolve(source, 'server.mjs'), '--export'], {
      cwd: root,
      env: { ...process.env, PROFILE_WORKSPACE: root, PROFILE_OUTPUT: output }
    });
    const html = readFileSync(resolve(output, 'report.html'), 'utf8');
    assert.match(html, /data:font\/woff2;base64,dGVzdCBmb250/);
    assert.doesNotMatch(html, /PERF_LIMITS|RUN_DATA|JET_FONT|SYNE_FONT|<\/script><script>/);
    return JSON.parse(JSON.parse(html.match(/const runs = JSON.parse\((.*)\);/)[1]));
  }
  assert.deepEqual(render(), []);
  const runs = Array.from({ length: 31 }, (_, i) => ({ i, message: '</script><script>' }));
  for (const run of runs)
    writeFileSync(
      resolve(output, 'runs', String(run.i).padStart(2, '0') + '.json'),
      JSON.stringify(run)
    );
  writeFileSync(resolve(output, 'runs', 'unfinished.json.tmp'), '{');
  assert.deepEqual(render(), runs.slice(1).reverse());
});
