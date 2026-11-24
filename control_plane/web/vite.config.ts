// The page a person opens: on 127.0.0.1 only, it tells the launcher the port it took, draws the app, and hands `/api` to the API
// with Host, Origin and cookies unchanged.
import { closeSync, writeSync } from 'node:fs';
import type { AddressInfo } from 'node:net';
import tailwindcss from '@tailwindcss/vite';
import vue from '@vitejs/plugin-vue';
import { defineConfig, type Plugin, type ViteDevServer } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const STRICT_PORT_ON = '1';
// Any number of leading slashes, since the API's PathNormaliser reads `//api//home` as `/api/home`. Nothing else is the API's.
const API_PATHS = '^/+api(?:[/?]|$)';
const LAUNCHER_CHECK_MS = 1000;
const ORPHAN_EXIT_CODE = 1;
// Signal 0 delivers nothing: it only asks whether a process with that pid exists.
const EXISTENCE_PROBE = 0;

const launcher = process.env;

// A server on a host and port is bound to an AddressInfo; one on a pipe, or not listening, has none.
function boundAddress(server: ViteDevServer): AddressInfo | undefined {
  const bound = server.httpServer?.address();
  return bound !== null && bound !== undefined && typeof bound !== 'string' ? bound : undefined;
}

function portReport(): Plugin {
  return {
    name: 'helm-cp-port-report',
    configureServer(server) {
      server.httpServer?.once('listening', () => {
        const bound = boundAddress(server);
        const reportFd = Number(launcher.HELM_CP_REPORT_FD);
        // No address closes the pipe unreported, and nothing starts.
        if (bound !== undefined) {
          writeSync(reportFd, `${JSON.stringify({ address: bound.address, port: bound.port })}\n`);
        }
        closeSync(reportFd);
      });
    },
  };
}

// EPERM means the pid exists under another user, so only "no such process" counts as gone.
function processExists(pid: number): boolean {
  try {
    process.kill(pid, EXISTENCE_PROBE);
    return true;
  } catch (error: unknown) {
    return error instanceof Error && 'code' in error && error.code === 'EPERM';
  }
}

// The launcher may die without a word (SIGKILL); a front end whose launcher is gone is an orphan, and ends itself.
// The launcher is looked up by pid, not as the parent, because a version manager's shim may sit between them.
function launcherWatchdog(): Plugin {
  return {
    name: 'helm-cp-launcher-watchdog',
    configureServer() {
      const launcherPid = Number(launcher.HELM_CP_LAUNCHER_PID);
      setInterval(() => {
        if (!processExists(launcherPid)) process.exit(ORPHAN_EXIT_CODE);
      }, LAUNCHER_CHECK_MS).unref();
    },
  };
}

export default defineConfig({
  clearScreen: false,
  logLevel: 'warn',
  server: {
    host: LOOPBACK_HOST,
    port: Number(launcher.HELM_CP_PREFERRED_PORT),
    strictPort: launcher.HELM_CP_STRICT_PORT === STRICT_PORT_ON,
    proxy: {
      [API_PATHS]: { target: launcher.HELM_CP_API_ORIGIN, changeOrigin: false, xfwd: false },
    },
  },
  plugins: [vue(), tailwindcss(), portReport(), launcherWatchdog()],
});
