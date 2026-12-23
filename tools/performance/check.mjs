import { workspace, report, output, repos } from './paths.mjs';
import { resolve } from 'node:path';
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const b = await chromium.launch();
try {
  const p = await b.newPage({ viewport: { width: 1440, height: 1000 } });
  let errors = [];
  p.on('pageerror', (e) => {
    errors.push(e.message);
    console.log(e.message);
  });
  await p.goto(process.argv[2] || pathToFileURL(report).href);
  await p.evaluate(() => document.fonts.ready);
  console.log(
    await p
      .locator('body')
      .innerText()
      .then((t) => t.slice(0, 500))
  );
  await p.screenshot({ path: resolve(output, 'preview.png') });
  const paths = repos.flatMap((repo) =>
    execFileSync('git', ['-C', resolve(workspace, repo), 'ls-files'], { encoding: 'utf8' })
      .split('\n')
      .filter((f) => /^(?:[\w-]+\/)?index\.html$/.test(f))
      .map((f) => repo + '/' + f.slice(0, -10))
  );
  const ids = await p.locator('[data-id]').evaluateAll((rows) => rows.map((row) => row.dataset.id));
  assert.deepEqual(ids.sort(), paths.sort());
  for (const id of ids) {
    await p.locator('[data-id="' + id + '"]').click();
    assert(
      await p
        .locator('#detail h2')
        .innerText()
        .then((t) => t.endsWith(id.slice(id.indexOf('/'))))
    );
    assert((await p.locator('#detail .resource').count()) > 0);
  }
  for (const repo of repos) {
    const n = paths.filter((id) => id.startsWith(repo + '/')).length;
    await p.locator('[data-filter="' + repo + '"]').click();
    assert.equal(await p.locator('[data-id]').count(), n);
  }
  await p.locator('[data-key="load"]').click();
  await p.locator('[data-id="ryusoh.github.io/p2/"]').click();
  assert.match(await p.locator('aside').innerText(), /Portfolio \/p2\//);
  await p.locator('[data-tab="large"]').click();
  await p.locator('[data-tab="scripts"]').click();
  const brief = p.waitForEvent('download');
  await p.click('#brief');
  assert.equal((await brief).suggestedFilename(), 'ryusoh.github.io-p2-performance.md');
  if ((await p.locator('#history option').count()) > 1) {
    assert((await p.locator('tbody tr td:last-child span').count()) > 0);
    await p.selectOption('#history', '1');
    assert.equal(await p.locator('#history').inputValue(), '1');
  }
  const dl = p.waitForEvent('download');
  await p.click('#csv');
  assert.equal((await dl).suggestedFilename(), 'performance.csv');
  for (const width of [390, 768, 1280, 1440]) {
    await p.setViewportSize({ width, height: 860 });
    assert(await p.evaluate(() => document.body.scrollWidth <= innerWidth));
    console.log(
      width,
      await p.locator('.scroll').evaluate((el) => el.scrollWidth - el.clientWidth)
    );
  }
  assert.deepEqual(errors, []);
} finally {
  await b.close();
}
