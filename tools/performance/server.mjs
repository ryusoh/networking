import { brief, budgets, floors } from './compare.mjs';
import { workspace, source, runsDir, report, ensureOutput } from './paths.mjs';
import { resolve } from 'node:path';
import http from 'node:http';
import { readFileSync, readdirSync, writeFileSync, renameSync } from 'node:fs';
import { profile } from './profile.mjs';

ensureOutput();
let status = { busy: false };
let latest;
function render() {
  const runs = readdirSync(runsDir)
    .filter((s) => s.endsWith('.json'))
    .sort()
    .reverse()
    .slice(0, 30)
    .map((file) => JSON.parse(readFileSync(resolve(runsDir, file))));
  const font = (path) =>
    'data:font/woff2;base64,' + readFileSync(resolve(workspace, path)).toString('base64');
  const html = readFileSync(resolve(source, 'index.html'), 'utf8')
    .replace("'PERF_LIMITS'", JSON.stringify({ budgets, floor: floors }))
    .replace('JET_FONT', font('fund/assets/fonts/webfonts/JetBrainsMono-Regular.woff2'))
    .replace('SYNE_FONT', font('ryusoh.github.io/assets/fonts/syne-latin.woff2'))
    .replace(/(["'])RUN_DATA\1/, () =>
      JSON.stringify(JSON.stringify(runs)).replaceAll('<', '\\u003c')
    );
  writeFileSync(report + '.tmp', html);
  renameSync(report + '.tmp', report);
  latest = runs[0];
  return html;
}
let html = render();
async function refresh() {
  if (status.busy) return;
  status = { busy: true, message: 'Launching Chromium' };
  try {
    await profile((message) => {
      status.message = message;
    });
    html = render();
    status = { busy: false, done: Date.now() };
  } catch (e) {
    console.error(e);
    status = { busy: false, error: e.message.slice(0, 180) };
  }
}
const port = Number(process.env.PORT || 4123);
const host = '127.0.0.1:' + port;
let hours = 0,
  timer;
function schedule(value) {
  clearInterval(timer);
  hours = value;
  if (hours) timer = setInterval(refresh, hours * 3600000);
}
if (!process.argv.includes('--export')) {
  http
    .createServer((req, res) => {
      if (req.headers.host !== host) return res.writeHead(403).end();
      res.setHeader('Cache-Control', 'no-store');
      if (req.url === '/')
        return res.writeHead(200, { 'Content-Type': 'text/html;charset=utf-8' }).end(html);
      if (req.method === 'GET' && req.url === '/api/performance') {
        res.setHeader('Content-Type', 'application/json');
        try {
          return res.end(JSON.stringify(brief(latest)));
        } catch (e) {
          return res.writeHead(latest ? 422 : 404).end(JSON.stringify({ error: e.message }));
        }
      }
      const local = req.method === 'POST' && req.headers.origin === 'http://' + host;
      if (req.url === '/run' && local) refresh();
      else if (local && /^\/schedule\/(0|1|6|24)$/.test(req.url))
        schedule(Number(req.url.split('/').pop()));
      else if (req.url !== '/status') return res.writeHead(404).end();
      res
        .writeHead(200, { 'Content-Type': 'application/json' })
        .end(JSON.stringify({ ...status, hours }));
    })
    .listen(port, '127.0.0.1', () => console.log('http://' + host));
  if ([1, 6, 24].includes(Number(process.env.PROFILE_HOURS)))
    schedule(Number(process.env.PROFILE_HOURS));
}
