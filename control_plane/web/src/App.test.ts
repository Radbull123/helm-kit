import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { expect, test } from 'vitest';
import App from './App.vue';
import { BUILT_SCHEMA } from './api/client';
import { homeView, type HomeEnvelope } from './api/views';
import CountBadge from './components/CountBadge.vue';
import Foot from './components/Foot.vue';
import { createAppRouter } from './router';

const FAILURE_NOTE = 'The last re-read failed (IsADirectoryError). Showing the copy read at 2026-11-18 08:00:00.';
// The server writes the read time in local time (pages.py:373), so the instant is built from local parts too.
const LOADED_AT = new Date(2026, 10, 18, 9, 0, 0).toISOString();
const READ_LINE = 'Read-only view of helm-memory, read at 2026-11-18 09:00:00.';

function homeEnvelope(failureNote: string): HomeEnvelope {
  return {
    schema: BUILT_SCHEMA, modules: ['billing'],
    meta: { memory_name: 'helm-memory', modules: ['billing'], loaded_at: LOADED_AT, failure_note: failureNote,
            waiting_total: 3, pr_url_base: null },
    view: { modules: [], columns: [], newest_decisions: [] },
  };
}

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
