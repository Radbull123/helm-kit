// An open hover card's rules: what it shows, how it stays and closes, and what it reads; entered by the record link as a
// screen draws it, inside the reader App.vue provides, the API answered path by path.
import { enableAutoUnmount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { api } from '../api/client';
import { fakeCardTimers, HOVER_CARD, mountLinks, pointAt, TASK, TASK_REPLY, TASK_ROUTE, TASK_TITLE } from '../cards/hoverCardRuns';
import { ok, scriptApi } from '../owner/screenRuns';

// openapi-fetch copies globalThis.fetch when a client is made, so this stands first to watch a client made at import time too.
const fetchedInputs = vi.hoisted(() => {
  const inputs: unknown[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (...args: Parameters<typeof fetch>) => {
    inputs.push(args[0]);
    return realFetch(...args);
  };
  return inputs;
});

enableAutoUnmount(afterEach);
beforeEach(fakeCardTimers);
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test('hoverCard__when_opened__then_it_makes_one_get_of_its_record_route_and_nothing_else', async () => {
  const sent = scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  const fetchesBefore = fetchedInputs.length;

  await pointAt(wrapper, TASK);
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain(TASK_TITLE));

  expect(api.GET).toHaveBeenCalledExactlyOnceWith('/api/tasks/{record_id}', expect.objectContaining({ params: { path: { record_id: 'BIL-9001' } } }));
  expect([sent.map((call) => call.route), fetchedInputs.length - fetchesBefore]).toEqual([[TASK_ROUTE], 0]);
});
