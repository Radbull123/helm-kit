import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { afterEach, expect, test, vi } from 'vitest';
import { BUILT_SCHEMA } from '../api/client';
import { waitingView, type ListQuery, type WaitingEnvelope } from '../api/views';
import type { WaitingItem } from '../blocks/waitingTypes';
import { createAppRouter } from '../router';
import WaitingScreen from './WaitingScreen.vue';

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 1, pr_url_base: null };
const DECISION: WaitingItem = {
  type: 'decision', id: 'D-CTO-0007', kind: 'decision', bound_id: 'D-CTO-0007', bound_kind: 'decision', rec_tag: 'rec:dd0a9124',
  bound_section: 'Decision', module: 'billing', status: 'pending-review', priority: null, created: '2026-11-05',
  title: 'Archive paid invoices after a year', sections: [], digest_day: '2026-11-05', held_decision: '', held_statement: '',
};
const SECOND = { ...DECISION, id: 'D-CTO-0008', bound_id: 'D-CTO-0008', title: 'Send reminders weekly' };
const DEFAULTS: ListQuery<'waiting'> = { type: [], module: '', priority: '', order: 'priority', open: '' };

async function mountWaiting(path: string, query: ListQuery<'waiting'>, items: WaitingEnvelope['view']['items'], openId: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(waitingView(query).key, {
    schema: BUILT_SCHEMA, meta: META,
    view: { chosen: query.type, counts: { decision: items.length }, items, open_id: openId, open_record: null, module: '', priority: '',
            order: 'priority', previous_id: '', next_id: '' },
  } satisfies WaitingEnvelope);
  const router = createAppRouter(createMemoryHistory());
  await router.push(path);
  const screen = mount(WaitingScreen, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await flushPromises();
  return screen;
}

test('waiting__when_an_item_is_open__then_the_list_link_keeps_the_filters_and_drops_the_open_item', async () => {
  const screen = await mountWaiting('/waiting?type=decision&open=D-CTO-0007', { ...DEFAULTS, type: ['decision'], open: 'D-CTO-0007' },
    [DECISION], 'D-CTO-0007');
  const list = screen.findAll('a').find((link) => link.text() === '← List');
  expect(list?.attributes('href')).toBe('/waiting?type=decision');
});

test('waiting__when_nothing_waits__then_it_says_so', async () => {
  const screen = await mountWaiting('/waiting', DEFAULTS, [], '');
  expect(screen.text()).toContain('Nothing waits on you here.');
});

test('waiting__when_no_item_is_asked_for__then_the_first_is_the_open_one', async () => {
  const screen = await mountWaiting('/waiting', DEFAULTS, [DECISION, SECOND], '');
  const next = screen.findAll('a').find((link) => link.text() === '↓ Next');
  expect([screen.text().includes('1 of 2'), next?.attributes('href')]).toEqual([true, '/waiting?open=D-CTO-0008#r-D-CTO-0008']);
});

// The queue as the server answers it: a fresh object for equal data, which is what a refetch of an unchanged queue brings.
function waitingEnvelope(): WaitingEnvelope {
  return {
    schema: BUILT_SCHEMA, meta: META,
    view: { chosen: [], counts: { decision: 1 }, items: [{ ...DECISION, created: '2026-11-17' }], open_id: '', open_record: null, module: '',
            priority: '', order: 'priority', previous_id: '', next_id: '' },
  };
}

vi.mock('../api/views', async (importOriginal) => {
  const original = await importOriginal<typeof import('../api/views')>();
  return { ...original, waitingView: vi.fn(original.waitingView) };
});

afterEach(() => vi.useRealTimers());

test('waiting__when_the_clock_passes_midnight_and_an_unchanged_queue_is_read_again__then_the_waited_days_move_on', async () => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(2026, 10, 18, 23, 50));
  vi.mocked(waitingView).mockImplementation((query) => ({
    key: ['/api/waiting', query],
    load: () => Promise.resolve({ data: waitingEnvelope(), response: new Response(null, { status: 200 }) }),
  }));
  const queryClient = new QueryClient();
  const router = createAppRouter(createMemoryHistory());
  await router.push('/waiting');
  const screen = mount(WaitingScreen, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await flushPromises();
  expect(screen.text()).toContain('1 day');

  vi.setSystemTime(new Date(2026, 10, 19, 0, 10));
  await queryClient.refetchQueries();
  await flushPromises();

  expect(screen.text()).toContain('2 days');
});
