// Not vite.config.ts: it refuses to load without the settings harness web's compose file gives it, which a test run has none of.
import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vitest/config';

// Local time must differ from UTC on every machine, CI's UTC runner included, or a getUTCHours slip stays green.
// Set here, in the main process, because `test.env` does not reach Date in worker threads (Vitest's common errors).
const TEST_TIME_ZONE = 'Pacific/Auckland';
process.env.TZ = TEST_TIME_ZONE;

export default defineConfig({
  plugins: [vue()],
  // The digest tests read the fixture the CLI's tests share, outside this folder; nothing else outside it may be read.
  server: { fs: { allow: ['.', '../../kit/tests/fixtures'] } },
  test: { environment: 'jsdom', include: ['src/**/*.test.ts'] },
});
