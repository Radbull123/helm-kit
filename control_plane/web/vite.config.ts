// The page a person opens: on 127.0.0.1 only, it tells the launcher the port it took and hands every path but its
// own to the API, with Host, Origin and cookies unchanged.
import { closeSync, writeSync } from 'node:fs';
import type { AddressInfo } from 'node:net';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const OWNER_HOST = 'helm-cp.localhost';
// Vite injects this file's own URL when it bundles the config, so this is control_plane/web wherever the copy lives.
const WEB_FOLDER = fileURLToPath(new URL('.', import.meta.url));
const STRICT_PORT_ON = '1';
// Vite's own paths (/@vite, /@fs, /@id), the app's sources and its packages stay with Vite; the rest is the API's.
const API_PATHS = '^/(?!@|src/|node_modules/)';

const LAUNCHER_CHECK_MS = 1000;
const ORPHAN_EXIT_CODE = 1;
// Signal 0 delivers nothing: it only asks whether a process with that pid exists.
const EXISTENCE_PROBE = 0;

const launcher = process.env;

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

const PAGE_HEADERS = { 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin' } as const;

function contentSecurityPolicy(port: number): string {
  const sockets = [LOOPBACK_HOST, 'localhost', OWNER_HOST].map((host) => `ws://${host}:${port}`).join(' ');
  return `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ${sockets}; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`;
}

// The port is the one Vite opened, known only once it listens, so the policy is written per request.
// A proxied reply that sets a header of the same name replaces it, so the API's pages keep their own.
function securityHeaders(): Plugin {
  return {
    name: 'helm-cp-security-headers',
    configureServer(server) {
      server.middlewares.use((_request, response, next) => {
        const { port } = server.httpServer?.address() as AddressInfo;
        response.setHeader('Content-Security-Policy', contentSecurityPolicy(port));
        for (const [name, value] of Object.entries(PAGE_HEADERS)) response.setHeader(name, value);
        next();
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
    allowedHosts: [OWNER_HOST],
    // Vite's default answers any localhost origin, another dev server's page included; nothing here is shared cross-origin.
    cors: false,
    // No deny list is given: a list would replace Vite's default (.env, .env.*, keys and certificates, .npmrc, .yarnrc.yml,
    // .git; vite/dist/node/chunks/node.js, serverConfigDefaults), and that default must hold.
    fs: { strict: true, allow: [WEB_FOLDER] },
    proxy: {
      [API_PATHS]: { target: launcher.HELM_CP_API_ORIGIN, changeOrigin: false, xfwd: false },
    },
  },
  plugins: [portReport(), launcherWatchdog(), securityHeaders()],
});
