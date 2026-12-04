// The page a person opens: served from the web container and published on 127.0.0.1 only, it draws the app, hands `/api` and the server's pages to the API (with Host, Origin and cookies unchanged), and serves nothing of its own folder but the app.
import type { IncomingMessage } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { Duplex } from 'node:stream';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import vue from '@vitejs/plugin-vue';
import { defineConfig, type Plugin, type ViteDevServer } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const LOCAL_HOST = 'localhost';
const OWNER_HOST = 'helm-cp.localhost';
// The names the Control Plane's own pages are opened on: only these may open the dev client's socket.
const OWN_HOSTS: readonly string[] = [LOOPBACK_HOST, LOCAL_HOST, OWNER_HOST];
// Vite injects this file's own URL when it bundles the config, so this is control_plane/web wherever the copy lives.
const WEB_FOLDER = fileURLToPath(new URL('.', import.meta.url));
// Below these, any depth. Each later slice deletes its entries; the last slice leaves only `api`.
const SERVER_PREFIX_PAGES = ['api', 'board', 'r', 'owner'];
// Only the page itself, with or without a query or trailing slashes; `/questions/<id>` is the app's.
const SERVER_EXACT_PAGES = ['questions', 'decisions', 'search', 'waiting', 'design'];
// Any number of leading slashes, since the API's PathNormaliser reads `//api//x` as `/api/x`; `/` and `/?…` are the server's home.
const SERVER_PATHS = `^/+(?:(?:${SERVER_PREFIX_PAGES.join('|')})(?:[/?]|$)|(?:(?:${SERVER_EXACT_PAGES.join('|')})/*)?(?:\\?|$))`;
// Vite 8.3.8's serverConfigDefaults.fs.deny, copied whole: a `deny` given here replaces that default, which Vite does
// not export. Re-copy it whenever the vite pin moves.
const VITE_DEFAULT_DENY = ['.env', '.env.*', '*.{crt,pem,key,p12,pfx,cer,der}', '.npmrc', '.yarnrc.yml', '**/.git/**'];
// The web folder's own configuration is not a page: Vite serves the app's sources, never these.
// Vite puts `**/` before a pattern with no slash (fsDenyGlob, node.js:37870 in 8.3.8), so a src/x.config.ts is refused too.
const CONFIG_FILES = ['package.json', 'package-lock.json', 'tsconfig.json', '*.config.ts', '*.config.js'];

const launcher = process.env;

// What `harness web` sets for the container. There is no default: a start from anywhere else refuses, naming the variable.
const MIN_PORT = 1;
const MAX_PORT = 65535;

function launchVariable(name: string): string {
  const value = launcher[name];
  if (value === undefined || value === '') {
    throw new Error(`harness web sets ${name}; start the Control Plane with harness web`);
  }
  return value;
}

function launchPort(): number {
  const port = Number(launchVariable('HELM_WEB_PORT'));
  if (!Number.isInteger(port) || port < MIN_PORT || port > MAX_PORT) {
    throw new Error('harness web sets HELM_WEB_PORT; start the Control Plane with harness web');
  }
  return port;
}

const WEB_HOST = launchVariable('HELM_WEB_HOST');
const WEB_PORT = launchPort();
// The proxy entry below reads it; checked here so a missing origin refuses before Vite serves anything.
launchVariable('HELM_CP_API_ORIGIN');

// A server on a host and port is bound to an AddressInfo; one on a pipe, or not listening, has none.
function boundAddress(server: ViteDevServer): AddressInfo | undefined {
  const bound = server.httpServer?.address();
  return bound !== null && bound !== undefined && typeof bound !== 'string' ? bound : undefined;
}

// Vite's own route to open a file in the owner's editor; nothing here uses it.
const EDITOR_OPENER_PATH = '/__open-in-editor';
const NOT_FOUND_STATUS = 404;

const PAGE_HEADERS = { 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin' } as const;

// Without a port no dev-client socket is allowed: the policy only narrows.
function contentSecurityPolicy(port: number | undefined): string {
  const sockets = port === undefined ? '' : OWN_HOSTS.map((host) => ` ws://${host}:${port}`).join('');
  return `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'${sockets}; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`;
}

// web.dev's policy also lets `same-site` through; here every port on 127.0.0.1 is one site, so that would let any
// other local dev server's page fetch and script these paths. Only the Control Plane's own origin passes.
const SAFE_FETCH_SITES = new Set(['same-origin', 'none']);
const NAVIGATION_METHODS = new Set(['GET', 'HEAD']);
const FORBIDDEN_STATUS = 403;

function header(request: IncomingMessage, name: string): string | undefined {
  const value = request.headers[name];
  return typeof value === 'string' ? value : undefined;
}

// web.dev's Fetch Metadata policy: another site's page may navigate to a page, never fetch, embed or script one.
// A request without Sec-Fetch-Site comes from no browser that sends it, so it passes, as the policy says.
function fromAnotherSite(request: IncomingMessage): boolean {
  const site = header(request, 'sec-fetch-site');
  if (site === undefined || SAFE_FETCH_SITES.has(site)) return false;
  const navigation = header(request, 'sec-fetch-mode') === 'navigate' && header(request, 'sec-fetch-dest') === 'document'
    && NAVIGATION_METHODS.has(request.method ?? '');
  return !navigation;
}

function ownOrigins(port: number): ReadonlySet<string> {
  return new Set(OWN_HOSTS.map((host) => `http://${host}:${port}`));
}

// Each guard is added in configureServer's body, so it runs before every other plugin's middleware, Vite's own routes and
// its proxy; enforce 'pre' and the first place in `plugins` keep that true whatever plugins are added later.
function controlPlaneGuards(): Plugin {
  return {
    name: 'helm-cp-guards',
    enforce: 'pre',
    configureServer(server) {
      // The port is the one Vite opened, known only once it listens, so the policy is written per request.
      // A proxied reply that sets a header of the same name replaces it, so the API's pages keep their own.
      server.middlewares.use((_request, response, next) => {
        response.setHeader('Content-Security-Policy', contentSecurityPolicy(boundAddress(server)?.port));
        for (const [name, value] of Object.entries(PAGE_HEADERS)) response.setHeader(name, value);
        next();
      });
      // Vite mounts this route itself, unguarded, and its host check lets any IP Host through: any page could open a file.
      server.middlewares.use(EDITOR_OPENER_PATH, (_request, response) => {
        response.statusCode = NOT_FOUND_STATUS;
        response.end();
      });
      server.middlewares.use((request, response, next) => {
        if (!fromAnotherSite(request)) {
          next();
          return;
        }
        response.statusCode = FORBIDDEN_STATUS;
        response.end();
      });
      // Prepended, so Vite's own upgrade listener finds the socket destroyed and writes no 101. An upgrade without Origin
      // is a client on this machine, not a page, and passes on Vite's Host check alone.
      server.httpServer?.prependListener('upgrade', (request: IncomingMessage, socket: Duplex) => {
        const origin = header(request, 'origin');
        const port = boundAddress(server)?.port;
        if (origin !== undefined && (port === undefined || !ownOrigins(port).has(origin))) socket.destroy();
      });
    },
  };
}

export default defineConfig({
  clearScreen: false,
  logLevel: 'warn',
  server: {
    host: WEB_HOST,
    port: WEB_PORT,
    strictPort: true,
    allowedHosts: [OWNER_HOST],
    // Vite's default answers any localhost origin, another dev server's page included; nothing here is shared cross-origin.
    cors: false,
    fs: { strict: true, allow: [WEB_FOLDER], deny: [...VITE_DEFAULT_DENY, ...CONFIG_FILES] },
    proxy: {
      // Vite reads a key that starts with `^` as a regular expression.
      [SERVER_PATHS]: { target: launcher.HELM_CP_API_ORIGIN, changeOrigin: false, xfwd: false },
    },
  },
  plugins: [controlPlaneGuards(), vue(), tailwindcss()],
});
