// The page a person opens: on 127.0.0.1 only, it tells the launcher the port it took, draws the app, hands /api and the
// pages the server still draws to the API (with Host, Origin and cookies unchanged), and serves nothing of its own folder
// but the app.
import { closeSync, writeSync } from 'node:fs';
import type { AddressInfo } from 'node:net';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import vue from '@vitejs/plugin-vue';
import { defineConfig, type Plugin, type ViteDevServer } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const LOCAL_HOST = 'localhost';
const OWNER_HOST = 'helm-cp.localhost';
// Vite injects this file's own URL when it bundles the config, so this is control_plane/web wherever the copy lives.
const WEB_FOLDER = fileURLToPath(new URL('.', import.meta.url));
const STRICT_PORT_ON = '1';
// Pages the server still draws; each slice that draws a screen in Vue takes its prefix out. Everything else is the app's.
const SERVER_PAGES = ['board', 'r', 'questions', 'decisions', 'search', 'waiting', 'owner', 'design'];
// Home (`/`, with or without a query) stays the server's until the app draws it. Any number of leading slashes, since
// the API's PathNormaliser reads `//board//team` as `/board/team`.
const API_PATHS = `^/+(?:$|\\?|(?:api|${SERVER_PAGES.join('|')})(?:[/?]|$))`;
// Vite 8.3.5's own default deny list, copied whole: a `deny` given here replaces the default rather than adding to it
// (mergeWithDefaultsRecursively), and the default is not exported. Source: node_modules/vite/dist/node/chunks/node.js,
// serverConfigDefaults.fs.deny (lines 25176-25183 in 8.3.5). Re-copy it whenever the vite pin moves.
const VITE_DEFAULT_DENY = ['.env', '.env.*', '*.{crt,pem,key,p12,pfx,cer,der}', '.npmrc', '.yarnrc.yml', '**/.git/**'];
// The web folder's own configuration is not a page: Vite serves the app's sources, never these.
// Vite puts `**/` before a pattern with no slash (fsDenyGlob, node.js:37957 in 8.3.5), so a src/x.config.ts is refused too.
const CONFIG_FILES = ['package.json', 'package-lock.json', 'tsconfig.json', '*.config.ts', '*.config.js'];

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

const PAGE_HEADERS = { 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin' } as const;

// Without a port no dev-client socket is allowed: the policy only narrows.
function contentSecurityPolicy(port: number | undefined): string {
  const sockets = port === undefined ? '' : [LOOPBACK_HOST, LOCAL_HOST, OWNER_HOST].map((host) => ` ws://${host}:${port}`).join('');
  return `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'${sockets}; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`;
}

// The port is the one Vite opened, known only once it listens, so the policy is written per request.
// A proxied reply that sets a header of the same name replaces it, so the API's pages keep their own.
function securityHeaders(): Plugin {
  return {
    name: 'helm-cp-security-headers',
    configureServer(server) {
      server.middlewares.use((_request, response, next) => {
        response.setHeader('Content-Security-Policy', contentSecurityPolicy(boundAddress(server)?.port));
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
    fs: { strict: true, allow: [WEB_FOLDER], deny: [...VITE_DEFAULT_DENY, ...CONFIG_FILES] },
    proxy: {
      [API_PATHS]: { target: launcher.HELM_CP_API_ORIGIN, changeOrigin: false, xfwd: false },
    },
  },
  plugins: [vue(), tailwindcss(), portReport(), launcherWatchdog(), securityHeaders()],
});
