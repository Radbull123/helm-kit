// One rule: memory text is shown as text, never as markup.
import tsParser from '@typescript-eslint/parser';
import pluginVue from 'eslint-plugin-vue';
import vueParser from 'vue-eslint-parser';

export default [
  {
    files: ['src/**/*.vue'],
    languageOptions: { parser: vueParser, parserOptions: { parser: tsParser, sourceType: 'module' } },
    plugins: { vue: pluginVue },
    rules: { 'vue/no-v-html': 'error' },
  },
];
