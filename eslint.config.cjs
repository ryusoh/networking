module.exports = [
  {
    ignores: [
      '**/node_modules/**',
      '**/_metadata/**',
      '**/coverage/**',
      'reports/performance/**',
      '**/dist/**',
      '**/*.min.js',
      '**/research/**',
      '**/venv/**'
    ]
  },
  {
    files: ['**/*.js'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        window: 'readonly',
        document: 'readonly',
        navigator: 'readonly',
        console: 'readonly',
        setTimeout: 'readonly',
        clearTimeout: 'readonly',
        setInterval: 'readonly',
        clearInterval: 'readonly',
        fetch: 'readonly',
        requestAnimationFrame: 'readonly',
        cancelAnimationFrame: 'readonly',
        chrome: 'readonly',
        MutationObserver: 'readonly',
        NodeFilter: 'readonly',
        Node: 'readonly',
        CSS: 'readonly',
        alert: 'readonly',
        confirm: 'readonly',
        URL: 'readonly',
        Blob: 'readonly',
        FileReader: 'readonly',
        sessionStorage: 'readonly',
        requestIdleCallback: 'readonly',
        MouseEvent: 'readonly',
        PointerEvent: 'readonly',
        CustomEvent: 'readonly',
        Event: 'readonly',
        DOMParser: 'readonly',
        Element: 'readonly',
        HTMLElement: 'readonly',
        HTMLImageElement: 'readonly',
        HTMLAnchorElement: 'readonly',
        HTMLInputElement: 'readonly'
      }
    },
    rules: {
      'no-undef': 'error',
      'no-unused-vars': ['warn', { args: 'after-used', ignoreRestSiblings: true }],
      // Complexity ratchet: error above max 20; eslint-suppressions.json
      // baselines the 6 legacy violations (ESLint bulk suppressions only apply
      // to errors), so only NEW or worsened violations fail. After fixing one,
      // run `npx eslint --prune-suppressions` to shrink the baseline.
      complexity: ['error', { max: 20 }],
      'no-unreachable': 'error',
      'no-constant-binary-expression': 'error',
      eqeqeq: ['warn', 'always', { null: 'ignore' }],
      'no-var': 'warn',
      'prefer-const': ['warn', { destructuring: 'all' }],
      'no-useless-return': 'warn',
      'no-extra-boolean-cast': 'warn',
      'no-multi-assign': 'warn',
      'no-lonely-if': 'warn',
      'no-else-return': 'warn',
      curly: ['error', 'all'],
      'no-trailing-spaces': 'warn',
      'eol-last': ['warn', 'always'],
      semi: ['warn', 'always'],
      quotes: ['warn', 'single', { avoidEscape: true }],
      'keyword-spacing': ['warn', { before: true, after: true }],
      'space-before-blocks': ['warn', 'always'],
      'comma-spacing': ['warn', { before: false, after: true }],
      'object-curly-spacing': ['warn', 'always'],
      'arrow-spacing': ['warn', { before: true, after: true }],
      'no-multi-spaces': ['warn'],
      'brace-style': ['warn', '1tbs', { allowSingleLine: true }],
      'no-multiple-empty-lines': ['warn', { max: 1, maxEOF: 1 }]
    }
  },
  {
    files: ['**/*.test.js'],
    languageOptions: {
      globals: {
        require: 'readonly',
        module: 'readonly',
        global: 'readonly',
        jest: 'readonly',
        describe: 'readonly',
        it: 'readonly',
        test: 'readonly',
        expect: 'readonly',
        beforeEach: 'readonly',
        afterEach: 'readonly',
        beforeAll: 'readonly',
        afterAll: 'readonly',
        __dirname: 'readonly'
      }
    },
    rules: {
      'no-undef': 'error'
    }
  },
  {
    // CommonJS test-support modules (not test files themselves).
    files: ['**/__tests__/helpers/**/*.js'],
    languageOptions: {
      globals: {
        require: 'readonly',
        module: 'readonly',
        __dirname: 'readonly'
      }
    }
  }
];
