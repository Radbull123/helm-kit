// The page a person opens: on 127.0.0.1 only, it tells the launcher the port it took and hands every path but its
// own to the API, with Host, Origin and cookies unchanged.
import { closeSync, writeSync } from 'node:fs';
import type { AddressInfo } from 'node:net';
import { defineConfig, type Plugin } from 'vite';

const LOOPBACK_HOST = '127.0.0.1';
const STRICT_PORT_ON = '1';
// Vite's own paths (/@vite, /@fs, /@id), the app's sources and its packages stay with Vite; the rest is the API's.
const API_PATHS = '^/(?!@|src/|node_modules/)';

const launcher = process.env;

function portReport(): Plugin {
  return {
    name: 'helm-cp-port-report',
    configureServer(server) {
      const httpServer = server.httpServer;
      httpServer?.once('listening', () => {
        const { address, port } = httpServer.address() as AddressInfo;
        const reportFd = Number(launcher.HELM_CP_REPORT_FD);
        writeSync(reportFd, `${JSON.stringify({ address, port })}\n`);
        closeSync(reportFd);
      });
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
  plugins: [portReport()],
});
