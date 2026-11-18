// Not vite.config.ts: its plugins report to the launcher's fd and watch the launcher's pid, which a test run has neither of.
import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [vue()],
  test: { environment: 'jsdom', include: ['src/**/*.test.ts'] },
});
