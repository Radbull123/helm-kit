// One rule, the one the spec names: memory text is shown as text, never as markup (I15).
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
