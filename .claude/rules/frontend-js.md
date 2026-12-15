---
paths:
  - 'adblock/**'
  - 'jsconfig.json'
  - 'eslint.config.cjs'
  - 'package.json'
  - 'jest.setup.js'
  - '.dependency-cruiser.cjs'
---

# Frontend JS & Adblock Extension Rules

- **Jest v29 pin:** Keep `jest` and `jest-environment-jsdom` pinned to v29 (`29.7.0`). v30/v26 break the `window.location` mocking used across `adblock` (`docs/ci-gotchas.md`).
- **`adblock/dist/` rebuild:** Chrome loads the unpacked extension from `adblock/dist/` (generated/gitignored), not `adblock/` directly. Whenever editing runtime files under `adblock/` (`manifest.json`, `*.js`, `*.html`, `css/*.css`, `_locales/`, `assets/`, `*.json`), run `bin/pack-extension adblock` before finishing.
- **MutationObserver guard:** Content scripts attach persistent observers that can fire asynchronously after jsdom tears down `document`. Any observer callback touching `document` must start with:

  ```js
  if (typeof document === 'undefined' || !document) {
    return;
  }
  ```

- **`eval` coverage:** Plain `eval(fs.readFileSync(...))` skips Jest instrumentation and reports 0%. Instrument first via `adblock/__tests__/helpers/instrument.js` (`instrumentFile` with an absolute path; use only on files un-`require`d elsewhere). `helpers/` is excluded from test discovery (`testPathIgnorePatterns`) and gets CommonJS globals in `eslint.config.cjs`.
- **Lint vs type-check:** `make lint` (`eslint`, complexity `<= 20`, `eslint-suppressions.json` frozen at `{}`) and `make depcheck` (`.dependency-cruiser.cjs`) are separate from `make type` (`tsc -p jsconfig.json --noEmit`). Verify both. Qualify browser globals outside `eslint.config.cjs` via `window.<Ctor>` or inline `/* global ... */`, and use bracket notation (`window['__NUXT__']`) for dynamic properties.
- **Coverage & testing:** `make test` enforces Jest `coverageThreshold` (statements/lines 86, branches 80, functions 85). Register new JS extensions in `collectCoverageFrom` (`package.json`) so `bin/coverage_rank.py` sees them. Iterate with `npx jest <path>`; `make mutate-js` (StrykerJS) is informational only.
- **Performance & dead code:** Hoist invariant `querySelector` and `RegExp`, early-return, and debounce in `adblock/*.js` observers; keep `.forEach` helpers small to stay under complexity 20. Search `git grep -n <target>` across all tracked files before deleting code (`background.js` listeners, re-exports, docs, skills, scripts).
