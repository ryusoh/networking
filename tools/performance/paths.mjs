import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mkdirSync } from 'node:fs';

export const source = fileURLToPath(new URL('.', import.meta.url));
export const workspace = resolve(process.env.PROFILE_WORKSPACE || resolve(source, '../../..'));
export const output = resolve(
  process.env.PROFILE_OUTPUT || resolve(source, '../../reports/performance')
);
export const runsDir = resolve(output, 'runs');
export const report = resolve(output, 'report.html');
export const repos = ['anki', 'fund', 'ryusoh.github.io'];
export function ensureOutput() {
  mkdirSync(runsDir, { recursive: true });
}
