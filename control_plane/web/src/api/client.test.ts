// @vitest-environment node
import { expect, test } from 'vitest';
import { BUILT_SCHEMA, createApiClient, settle, type ApiResult, type ViewEnvelope } from './client';

const ORIGIN = 'http://127.0.0.1:18800';
const META = {
  memory_name: 'helm-memory', modules: ['billing'], loaded_at: '2026-11-18T09:00:00Z',
  failure_note: '', waiting_total: 0, pr_url_base: null,
};
const HOME = { modules: [], columns: ['Pending', 'In progress', 'Blocked', 'Done'], newest_decisions: [] };
const ENVELOPE = { schema: BUILT_SCHEMA, meta: META, view: HOME };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function readHome(answer: () => Promise<Response>): Promise<ApiResult<ViewEnvelope>> {
  return settle(createApiClient({ baseUrl: ORIGIN, fetch: answer }).GET('/api/home'));
}

test.each([
  ['an envelope of the built schema', 'the envelope', () => Promise.resolve(json(200, ENVELOPE)), { ok: true, envelope: ENVELOPE }],
  ['a 502 page from the proxy', 'server-down', () => Promise.resolve(new Response('<html><body>Bad Gateway</body></html>',
    { status: 502, headers: { 'Content-Type': 'text/html' } })), { ok: false, error: { kind: 'server-down' } }],
  ['a network error', 'server-down', () => Promise.reject(new TypeError('fetch failed')), { ok: false, error: { kind: 'server-down' } }],
  ['a 200 that is not JSON', 'server-down', () => Promise.resolve(new Response('<!doctype html><div id="app"></div>',
    { status: 200, headers: { 'Content-Type': 'text/html' } })), { ok: false, error: { kind: 'server-down' } }],
  ['an envelope of another schema', 'stale', () => Promise.resolve(json(200, { ...ENVELOPE, schema: BUILT_SCHEMA + 1 })),
    { ok: false, error: { kind: 'stale' } }],
  ['a 200 of the built schema without a view', 'server-down', () => Promise.resolve(json(200, { schema: BUILT_SCHEMA })),
    { ok: false, error: { kind: 'server-down' } }],
])('apiReply__when_%s__then_it_is_read_as_%s', async (_case, _problem, answer, expected) => {
  expect(await readHome(answer)).toEqual(expected);
});

test.each([
  [404, 'not found', { kind: 'not-found' }],
  [405, 'writes are not enabled', { kind: 'off' }],
  [403, 'forbidden host', { kind: 'refused', reason: 'forbidden host' }],
  [500, 'server error', { kind: 'server-down' }],
])('apiReply__when_an_error_envelope_arrives__then_its_status_names_the_problem (%i)', async (status, message, problem) => {
  const answer = () => Promise.resolve(json(status, { schema: BUILT_SCHEMA, error: message }));
  expect(await readHome(answer)).toEqual({ ok: false, error: problem });
});
