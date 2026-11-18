import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { afterEach, expect, test, vi } from 'vitest';
import App from './App.vue';
import { api, BUILT_SCHEMA } from './api/client';
import { homeView, searchView, type HomeEnvelope, type SearchEnvelope } from './api/views';
import CountBadge from './components/CountBadge.vue';
import Foot from './components/Foot.vue';
import Note from './components/Note.vue';
import { problemSentence } from './api/problems';
import { createAppRouter } from './router';

const FAILURE_NOTE = 'The last re-read failed (IsADirectoryError). Showing the copy read at 2026-11-18 08:00:00.';
// The server writes the read time in local time (`PageDrawer.frame` in pages.py), so the instant is built from local parts too.
const LOADED_AT = new Date(2026, 10, 18, 9, 0, 0).toISOString();
const READ_LINE = 'Read-only view of helm-memory, read at 2026-11-18 09:00:00.';

function homeEnvelope(failureNote: string): HomeEnvelope {
  return {
    schema: BUILT_SCHEMA,
    meta: { memory_name: 'helm-memory', modules: ['billing'], loaded_at: LOADED_AT, failure_note: failureNote,
            waiting_total: 3, pr_url_base: null },
    view: { modules: [], columns: [], newest_decisions: [] },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test.each([
  ['a fresh read', '', 1],
  ['a failed reload', FAILURE_NOTE, 2],
])('frame__when_the_view_comes_from_%s__then_it_shows_the_memory_the_waiting_count_and_only_a_set_note', async (_case, failureNote, footLines) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });  // the seeded read is the only read
  queryClient.setQueryData(homeView.key, homeEnvelope(failureNote));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/no/such/screen');
  const frame = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });

  const feet = frame.findAllComponents(Foot).map((foot) => foot.text());
  expect(feet).toHaveLength(footLines);
  expect(feet[0]).toBe(READ_LINE);
  expect(feet.slice(1)).toEqual(failureNote ? [failureNote] : []);
  expect(frame.getComponent(CountBadge).text()).toBe('3');
});

test('search__when_the_words_are_a_records_id__then_the_record_s_own_address_replaces_the_search', async () => {
  const found: SearchEnvelope = { ...homeEnvelope(''), view: { hits: [], go_to: { id: 'BIL-001', kind: 'task' } } };
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(searchView('bil-001').key, found);
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  await router.push('/search?q=bil-001');

  mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await flushPromises();

  expect(router.currentRoute.value.fullPath).toBe('/tasks/BIL-001');

  router.back();  // replaced: one step back leaves the search behind; after a push it would land on the search itself
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe('/');
});

const REFUSED_SENTENCE = problemSentence({ kind: 'refused', reason: 'forbidden host' });

function refuseEveryRead(): void {
  vi.spyOn(api, 'GET').mockResolvedValue({ error: { schema: BUILT_SCHEMA, error: 'forbidden host' }, response: new Response(null, { status: 403 }) });
}

test.each([
  ['questions', '/questions'],
  ['decisions', '/decisions'],
  ['board', '/modules/billing/board'],
  ['search', '/search?q=words'],
])('%s_screen__when_its_own_read_is_refused__then_the_screen_shows_why_in_a_note', async (_screen, path) => {
  // Only the screen's own read is asked: Home is seeded below and stays fresh.
  refuseEveryRead();
  const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  queryClient.setQueryData(homeView.key, homeEnvelope(''));
  const router = createAppRouter(createMemoryHistory());
  await router.push(path);

  const frame = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await vi.waitFor(() => expect(frame.findAllComponents(Note).map((note) => note.text())).toEqual([REFUSED_SENTENCE]));
});

test('screen__when_every_read_is_refused__then_the_same_sentence_is_shown_once', async () => {
  refuseEveryRead();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/questions');

  const frame = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await vi.waitFor(() => expect(frame.findAllComponents(Note).length).toBeGreaterThan(0));
  await flushPromises();

  expect(frame.findAllComponents(Note).map((note) => note.text())).toEqual([REFUSED_SENTENCE]);
});

test('screen__when_the_frame_and_the_screen_fail_with_different_sentences__then_both_are_shown', async () => {
  vi.spyOn(api, 'GET').mockImplementation((async (path: string) =>
    path === '/api/home'
      ? { error: { schema: BUILT_SCHEMA, error: 'forbidden host' }, response: new Response(null, { status: 403 }) }
      : { error: { schema: BUILT_SCHEMA }, response: new Response(null, { status: 404 }) }) as typeof api.GET);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/questions');

  const frame = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await vi.waitFor(() => expect(frame.findAllComponents(Note)).toHaveLength(2));

  expect(frame.findAllComponents(Note).map((note) => note.text()).sort())
    .toEqual([REFUSED_SENTENCE, problemSentence({ kind: 'not-found' })].sort());
});
