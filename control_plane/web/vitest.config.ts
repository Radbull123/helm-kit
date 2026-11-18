// Not vite.config.ts: its plugins report to the launcher's fd and watch the launcher's pid, which a test run has neither of.
import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vitest/config';

// Local time must differ from UTC on every machine, CI's UTC runner included, or a getUTCHours slip stays green.
// Set here, in the main process, because `test.env` does not reach Date in worker threads (Vitest's common errors).
const TEST_TIME_ZONE = 'Pacific/Auckland';
process.env.TZ = TEST_TIME_ZONE;

export default defineConfig({
  plugins: [vue()],
  test: { environment: 'jsdom', include: ['src/**/*.test.ts'] },
});
