import { chromium } from 'playwright';
import http from 'node:http';
import { createReadStream, realpathSync, statSync, writeFileSync, renameSync } from 'node:fs';
import { resolve } from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { workspace, runsDir, repos, ensureOutput } from './paths.mjs';
const types = {
  html: 'text/html',
  js: 'text/javascript',
  mjs: 'text/javascript',
  css: 'text/css',
  json: 'application/json',
  svg: 'image/svg+xml',
  wasm: 'application/wasm',
  woff2: 'font/woff2',
  jpg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  webmanifest: 'application/manifest+json'
};
function site(root) {
  return http.createServer((req, res) => {
    try {
      let path = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
      if (path.endsWith('/')) path += 'index.html';
      const file = realpathSync(root + path);
      if (
        !file.startsWith(root + '/') ||
        !/^\/(graph\/(?:graph|history)_data\.json$|index\.html|[\w-]+\/index\.html|(?:assets|css|js|data|dist)\/|[\w.-]+\.(?:js|webmanifest|json|ico)$)/.test(
          file.slice(root.length)
        )
      )
        throw Error();
      const stat = statSync(file);
      if (!stat.isFile()) throw Error();
      res.writeHead(200, {
        'Content-Type': types[file.split('.').pop()] || 'application/octet-stream',
        'Content-Length': stat.size
      });
      if (req.method === 'HEAD') return res.end();
      const stream = createReadStream(file);
      res.on('close', () => stream.destroy());
      stream.on('error', () => res.destroy()).pipe(res);
    } catch {
      res.writeHead(404).end();
    }
  });
}
function observe() {
  performance.setResourceTimingBufferSize(3000);
  const p = (window.profileData = {
    cls: 0,
    scripts: [],
    tasks: [],
    lcp: null
  });
  let first = -Infinity,
    last = 0,
    sum = 0;
  for (const type of [
    'largest-contentful-paint',
    'layout-shift',
    'longtask',
    'long-animation-frame'
  ]) {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        if (type === 'long-animation-frame') {
          for (const s of e.scripts)
            if (s.duration >= 30)
              p.scripts.push({
                ms: s.duration,
                path: (s.sourceURL || s.invoker)
                  .replace(location.origin, '')
                  .split('?')[0]
                  .slice(0, 120),
                fn: s.sourceFunctionName
              });
        } else if (type === 'longtask') p.tasks.push([e.startTime, e.duration]);
        else if (type === 'largest-contentful-paint') {
          p.lcp = e.startTime;
          p.element = e.url
            ? new URL(e.url).pathname.slice(0, 150)
            : e.element?.tagName + '#' + (e.element?.id || '');
        } else if (!e.hadRecentInput) {
          if (e.startTime - last >= 1000 || e.startTime - first >= 5000) {
            first = e.startTime;
            sum = 0;
          }
          last = e.startTime;
          sum += e.value;
          p.cls = Math.max(p.cls, sum);
        }
      }
    }).observe({ type, buffered: true });
  }
}
async function sample(browser, url) {
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    serviceWorkers: 'block'
  });
  const deadline = setTimeout(() => ctx.close().catch(() => {}), 90000);
  try {
    const page = await ctx.newPage();
    const errors = new Set();
    const short = (s) => s.split('?')[0].replace(new URL(url).origin, '').slice(0, 160);
    page.on('pageerror', (e) => errors.add(e.message.slice(0, 150)));
    page.on('response', (r) => {
      if (r.status() >= 400) errors.add(r.status() + ' ' + short(r.url()));
    });
    page.on('requestfailed', (r) => {
      if (!r.failure()?.errorText.includes('ABORTED'))
        errors.add(r.failure()?.errorText + ' ' + short(r.url()));
    });
    await page.addInitScript(observe);
    const resp = await page.goto(url, { timeout: 15000 });
    if (!resp.ok()) throw Error('HTTP ' + resp.status());
    await page.waitForTimeout(1800);
    await page.evaluate(
      () =>
        new Promise((ok) =>
          requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(ok, 50)))
        )
    );
    const result = await page.evaluate(() => {
      window.profileData.scripts.sort((a, b) => b.ms - a.ms).splice(8);
      const n = performance.getEntriesByType('navigation')[0],
        p = window.profileData;
      const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? null;
      const resources = performance.getEntriesByType('resource').map((e) => ({
        path: e.name.split('?')[0].replace(location.origin, '').slice(0, 150),
        type: e.initiatorType,
        start: e.startTime,
        ms: e.duration,
        kb: e.transferSize / 1024
      }));
      return {
        ...p,
        fcp,
        ttfb: n.responseStart,
        load: n.loadEventEnd,
        dcl: n.domContentLoadedEventEnd,
        blocking:
          fcp === null
            ? null
            : p.tasks.reduce((a, [s, d]) => a + Math.max(0, s + d - Math.max(fcp, s) - 50), 0),
        kb: resources.reduce((s, r) => s + r.kb, n.transferSize / 1024),
        requests: resources.length + 1,
        slow: resources.sort((a, b) => b.ms - a.ms).slice(0, 10),
        large: resources.sort((a, b) => b.kb - a.kb).slice(0, 8)
      };
    });
    return { ...result, errors: [...errors].slice(0, 12) };
  } catch (e) {
    return { error: e.message.split('\n')[0] };
  } finally {
    clearTimeout(deadline);
    await ctx.close();
  }
}
export async function profile(progress = console.log) {
  ensureOutput();
  const browser = await chromium.launch();
  const run = {
    date: new Date().toISOString(),
    browser: browser.version(),
    repos: {},
    pages: []
  };
  try {
    for (const repo of repos) {
      const root = resolve(workspace, repo);
      const git = (...args) =>
        execFileSync('git', ['-C', root, ...args], { encoding: 'utf8' }).trim();
      run.repos[repo] =
        git('rev-parse', '--short', 'HEAD') + (git('status', '--porcelain') ? '*' : '');
      const server = site(root);
      await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
      try {
        const paths = git('ls-files')
          .split('\n')
          .filter((s) => /^(?:[\w-]+\/)?index\.html$/.test(s))
          .map((s) => '/' + s.replace('index.html', ''))
          .sort();
        for (const path of paths) {
          const samples = [];
          for (let i = 1; i <= 3; i++) {
            progress(repo + path + ' · ' + i + '/3');
            samples.push(await sample(browser, 'http://127.0.0.1:' + server.address().port + path));
          }
          run.pages.push({ repo, path, samples });
        }
      } finally {
        server.close();
      }
    }
  } finally {
    await browser.close();
  }
  const file = resolve(runsDir, run.date.replaceAll(':', '-') + '.json');
  writeFileSync(file + '.tmp', JSON.stringify(run));
  renameSync(file + '.tmp', file);
  return run;
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await profile();
