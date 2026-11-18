// The page a person opens: on 127.0.0.1 only, it tells the launcher the port it took and hands every path but its
// own to the API, with Host, Origin and cookies unchanged.
import { closeSync, writeSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const STRICT_PORT_ON = '1';
// Vite's own paths (/@vite, /@fs, /@id), the app's sources and its packages stay with Vite; the rest is the API's.
const API_PATHS = '^/(?!@|src/|node_modules/)';

const launcher = process.env;
const PARENT_CHECK_MS = 1000;

function portReport(): Plugin {
  return {
    name: 'helm-cp-port-report',
    configureServer(server) {
      const httpServer = server.httpServer;
      httpServer?.once('listening', () => {
        const bound = httpServer.address();
        const reportFd = Number(launcher.HELM_CP_REPORT_FD);
        // A server on a host and port is bound to an AddressInfo; anything else closes the pipe unreported, and nothing starts.
        if (bound !== null && typeof bound !== 'string') {
          writeSync(reportFd, `${JSON.stringify({ address: bound.address, port: bound.port })}\n`);
        }
        closeSync(reportFd);
      });
    },
  };
}

// The launcher may die without a word (SIGKILL); a front end whose parent changed is an orphan, and ends itself.
function parentWatchdog(): Plugin {
  return {
    name: 'helm-cp-parent-watchdog',
    configureServer() {
      const launcherPid = Number(launcher.HELM_CP_PARENT_PID);
      setInterval(() => {
        if (process.ppid !== launcherPid) process.exit(0);
      }, PARENT_CHECK_MS).unref();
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
  plugins: [portReport(), parentWatchdog()],
});
