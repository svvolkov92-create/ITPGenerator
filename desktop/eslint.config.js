// Экранная часть — обычные <script> с одной областью имён, поэтому проверяется склейкой: desktop/lint_ui.sh
const browser = `window document localStorage location fetch setTimeout clearTimeout setInterval clearInterval MutationObserver requestAnimationFrame
  history navigator matchMedia console Blob URL FileReader DOMParser ResizeObserver getComputedStyle CSS structuredClone innerWidth
  innerHeight addEventListener BroadcastChannel prompt Event KeyboardEvent`.split(/\s+/);

module.exports = [
  {
    files: ['**/*.js'],
    languageOptions: {sourceType: 'script', ecmaVersion: 'latest', globals: Object.fromEntries(browser.map(x => [x, 'readonly']))},
    rules: {
      'no-undef': 'error',
      'no-unused-vars': ['error', {args: 'none', caughtErrors: 'none', ignoreRestSiblings: true}],
      'no-redeclare': 'error',
      'no-dupe-keys': 'error',
      'no-dupe-else-if': 'error',
      'no-unreachable': 'error',
      'no-const-assign': 'error',
      'no-self-assign': 'error',
    },
  },
];
