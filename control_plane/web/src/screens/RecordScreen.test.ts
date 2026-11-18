import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, type Router } from 'vue-router';
import { expect, test } from 'vitest';
import App from '../App.vue';
import { BUILT_SCHEMA } from '../api/client';
import type { RecordCollection, RecordKind } from '../api/tokens';
import { recordView, type RecordEnvelope } from '../api/views';
import { createAppRouter } from '../router';

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 0, pr_url_base: null };

function recordEnvelope(id: string, kind: RecordKind): RecordEnvelope {
  return {
    schema: BUILT_SCHEMA, meta: META,
    view: { id, kind, kind_label: kind, module: 'billing', status: 'active', title: [{ text: id }], facts: [], sections: [], answer: null,
            related: [], prs: [], created: '2026-11-01' },
  };
}

// The read is seeded because the rule sits above the API; the e2e test of this task crosses the real one (test-policy §3.1).
async function opened(seeded: readonly (readonly [RecordCollection, string, RecordKind])[], path: string): Promise<Router> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  for (const [collection, id, kind] of seeded) queryClient.setQueryData(recordView(collection, id).key, recordEnvelope(id, kind));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  await router.push(path);
  mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await flushPromises();
  return router;
}

test('recordScreen__when_the_view_is_the_addressed_record_of_another_kind__then_the_address_becomes_its_own', async () => {
  const router = await opened([['tasks', 'D-T-0001', 'decision']], '/tasks/D-T-0001');
  expect(router.currentRoute.value.fullPath).toBe('/decisions/D-T-0001');

  router.back();  // replaced: one step back leaves the wrong-kind address behind; after a push it would land on it
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe('/');
});

test('recordScreen__when_a_record_links_to_a_record_of_another_kind__then_the_address_stays_on_the_linked_record', async () => {
  const router = await opened([['decisions', 'D-T-0001', 'decision']], '/decisions/D-T-0001');

  await router.push('/tasks/BIL-001');  // unseeded and disabled, so useView keeps the decision's view while the task "loads"
  await flushPromises();

  expect(router.currentRoute.value.fullPath).toBe('/tasks/BIL-001');
});
