// What the owner screens' tests share: the API answered in its place, path by path, as openapi-fetch resolves a reply, with every
// call kept so a test reads what a screen sent; and the app's router, a fresh Vue Query and a page address to mount a screen with.
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, type DOMWrapper, type GlobalMountOptions, type VueWrapper } from '@vue/test-utils';
import { vi } from 'vitest';
import { createMemoryHistory, type Router } from 'vue-router';
import { api } from '../api/client';
import type { AccessReply, CliResult, OwnerSessionReply } from '../api/owner';
import { QUERY_DEFAULTS } from '../queryDefaults';
import { createAppRouter } from '../router';
import { PAGE_PLACE, type PagePlace } from './ownerOrigin';

export const OWNER_PLACE: PagePlace = { hostname: 'helm-cp.localhost', port: '18800' };
export const LOOPBACK_PLACE: PagePlace = { hostname: '127.0.0.1', port: '18800' };
export const CSRF = 'c'.repeat(64);
export const ENDS_AT = '2026-12-04T09:00:00Z';
const HTTP_ERROR_FIRST = 400;

export interface ScriptedReply {
  readonly status: number;
  readonly body: unknown;
  readonly answeredAfter?: Promise<void>;  // the reply comes only once this settles
}

/** A reply that waits until the test lets it go, so a test can act while its request is still in flight. */
export interface HeldReply {
  readonly reply: ScriptedReply;
  readonly release: () => void;
}

export interface SentCall {
  readonly route: string;
  readonly body: unknown;
  readonly params: unknown;
}

export function ok(body: unknown): ScriptedReply {
  return { status: 200, body };
}

export function heldReply(answer: ScriptedReply): HeldReply {
  let release = (): void => undefined;
  const answeredAfter = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { reply: { ...answer, answeredAfter }, release };
}

export function refusedFor(status: number, reason: string, detail?: string, refusal?: string): ScriptedReply {
  return { status, body: { type: 'about:blank', title: 'x', status, reason, ...(detail === undefined ? {} : { detail }), ...(refusal === undefined ? {} : { refusal }) } };
}

export const NOT_FOUND: ScriptedReply = { status: 404, body: { type: 'about:blank', title: 'Not Found', status: 404 } };
/** A status change harness owner wrote, as the change route answers it. */
export const WRITTEN_CHANGE: CliResult = { status: 'written', records: [], commits: ['c0ffee2'], released: [], answered: [], echo: '', reason: '',
  rec_tag: '', current_rec_tag: '', current_status: 'done', refusal: '', preview: null };
export const NO_ANSWER: ScriptedReply = { status: 502, body: '<html>Bad Gateway</html>' };  // a proxy's page: the API did not answer
export const WRITES_ON = ok({ writes: 'on', env_file: null } satisfies AccessReply);
export const WRITES_OFF = ok({ writes: 'off', env_file: '~/project/.env' } satisfies AccessReply);
export const LOCKED = ok({ state: 'locked', csrf: null, ends_at: null } satisfies OwnerSessionReply);
export const UNLOCKED = ok({ state: 'unlocked', csrf: CSRF, ends_at: ENDS_AT } satisfies OwnerSessionReply);

// openapi-fetch's calls are generic over their path; the stand-in answers any path, so it is cast once, here.
export function scriptApi(replies: Readonly<Record<string, ScriptedReply>>): SentCall[] {
  const sent: SentCall[] = [];
  const answer = (method: string) => (path: string, init?: { readonly body?: unknown; readonly params?: unknown }): Promise<unknown> => {
    const route = `${method} ${path}`;
    sent.push({ route, body: init?.body, params: init?.params });
    const reply = replies[route];
    if (reply === undefined) return Promise.reject(new TypeError(`no reply scripted for ${route}`));
    const response = new Response(null, { status: reply.status });
    const settled = reply.status < HTTP_ERROR_FIRST ? { data: reply.body, response } : { error: reply.body, response };
    return reply.answeredAfter === undefined ? Promise.resolve(settled) : reply.answeredAfter.then(() => settled);
  };
  vi.spyOn(api, 'GET').mockImplementation(answer('GET') as never);
  vi.spyOn(api, 'POST').mockImplementation(answer('POST') as never);
  return sent;
}

export function sentTo(sent: readonly SentCall[], route: string): readonly unknown[] {
  return sent.filter((call) => call.route === route).map((call) => call.body);
}

/** The path parameters each call to the route sent, in order. */
export function paramsSentTo(sent: readonly SentCall[], route: string): readonly unknown[] {
  return sent.filter((call) => call.route === route).map((call) => call.params);
}

export interface ScreenSetup {
  readonly router: Router;
  readonly queryClient: QueryClient;
  readonly global: GlobalMountOptions;
}

export async function screenSetup(path: string, place: PagePlace): Promise<ScreenSetup> {
  const router = createAppRouter(createMemoryHistory());
  await router.push(path);
  // The app's own defaults, but a read that gives up does so at once.
  const queryClient = new QueryClient({ defaultOptions: { ...QUERY_DEFAULTS, queries: { ...QUERY_DEFAULTS.queries, retryDelay: 0 } } });
  return { router, queryClient, global: { plugins: [router, [VueQueryPlugin, { queryClient }]], provide: { [PAGE_PLACE as symbol]: place } } };
}

export function buttonNamed(wrapper: Pick<VueWrapper, 'findAll'>, name: string): DOMWrapper<HTMLButtonElement> {
  const button = wrapper.findAll('button').find((found) => found.text() === name);
  if (button === undefined) throw new Error(`no button named ${name}`);
  return button;
}

/** Presses each named button in turn, letting every reply that is not held arrive before the next. */
export async function press(wrapper: Pick<VueWrapper, 'findAll'>, ...names: readonly string[]): Promise<void> {
  for (const name of names) {
    await buttonNamed(wrapper, name).trigger('click');
    await flushPromises();
  }
}

// The places a confirm token must never reach: the address, the router's path and both Web Storages.
export function heldInTheBrowser(token: string, router: Router): boolean {
  const stored = [localStorage, sessionStorage].flatMap((storage) => Array.from({ length: storage.length }, (_, index) => {
    const key = storage.key(index) ?? '';
    return `${key}=${storage.getItem(key) ?? ''}`;
  }));
  return [window.location.href, router.currentRoute.value.fullPath, ...stored].some((text) => text.includes(token));
}
