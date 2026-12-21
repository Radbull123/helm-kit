// @vitest-environment node
import { expect, test } from 'vitest';
import { createApiClient, readReply, settle, type ReplyResult } from './client';
import type { MemoryReply } from './resources';

const ORIGIN = 'http://127.0.0.1:18800';
const MEMORY: MemoryReply = { name: 'helm-memory', modules: ['billing'], loaded_at: '2026-11-18T09:00:00Z', reload_failure: null };

function problem(status: number, members: Readonly<Record<string, unknown>> = {}): unknown {
  return { type: 'about:blank', title: 'x', status, ...members };
}

function answer(status: number, body: unknown, type = 'application/problem+json'): () => Promise<Response> {
  const text = typeof body === 'string' ? body : JSON.stringify(body);
  return () => Promise.resolve(new Response(text, { status, headers: { 'Content-Type': type } }));
}

function readMemory(reply: () => Promise<Response>): Promise<ReplyResult<MemoryReply>> {
  return settle(createApiClient({ baseUrl: ORIGIN, fetch: reply }).GET('/api/memory'));
}

test.each<[string, () => Promise<Response>, ReplyResult<MemoryReply>]>([
  ['a 404 problem', answer(404, problem(404)), { ok: false, problem: { kind: 'not-found' } }],
  ['a 403 problem', answer(403, problem(403)), { ok: false, problem: { kind: 'refused', status: 403 } }],
  ['a 500 problem', answer(500, problem(500)), { ok: false, problem: { kind: 'refused', status: 500 } }],
  ['a 403 problem naming the owner check that refused', answer(403, problem(403, { reason: 'csrf' })),
    { ok: false, problem: { kind: 'refused', status: 403, reason: 'csrf' } }],
  ["a 409 problem carrying the CLI's reason", answer(409, problem(409, { reason: 'cli', detail: 'D-T-9102 changed after the page showed it' })),
    { ok: false, problem: { kind: 'refused', status: 409, reason: 'cli', detail: 'D-T-9102 changed after the page showed it' } }],
  ['a network error', () => Promise.reject(new TypeError('fetch failed')), { ok: false, problem: { kind: 'server-down' } }],
  ['an HTML body from the proxy', answer(502, '<html>Bad Gateway</html>', 'text/html'), { ok: false, problem: { kind: 'server-down' } }],
  // Vite's own refusal of another site has no body, which openapi-fetch reads on a path of its own.
  ['an empty 403 from Vite', () => Promise.resolve(new Response(null, { status: 403, headers: { 'Content-Length': '0' } })), { ok: false, problem: { kind: 'server-down' } }],
])('reply__when_%s_arrives__then_it_is_one_named_problem', async (_case, reply, expected) => {
  expect(await readMemory(reply)).toEqual(expected);
});

test('reply__when_a_record_arrives__then_it_is_the_value', async () => {
  expect(await readMemory(answer(200, MEMORY, 'application/json'))).toEqual({ ok: true, value: MEMORY });
});

test('readReply__when_a_move_is_refused_as_stale__then_the_problem_carries_the_refusal_and_the_current_status', () => {
  const body = problem(409, { reason: 'cli', detail: 'x', refusal: 'stale', current_status: 'blocked' });

  expect(readReply<unknown>(409, body)).toEqual({ ok: false, problem: { kind: 'refused', status: 409, reason: 'cli', detail: 'x',
    refusal: 'stale', currentStatus: 'blocked' } });
});
