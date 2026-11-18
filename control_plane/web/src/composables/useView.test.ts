import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { computed, defineComponent, ref } from 'vue';
import { expect, test, vi } from 'vitest';
import { BUILT_SCHEMA, createApiClient, type ApiError, type ViewEnvelope } from '../api/client';
import type { ViewSource } from '../api/views';
import { useView, type ViewState } from './useView';

const ORIGIN = 'http://127.0.0.1:18800';

function errorEnvelope(status: number, message: string): () => Promise<Response> {
  return () => Promise.resolve(new Response(JSON.stringify({ schema: BUILT_SCHEMA, error: message }),
    { status, headers: { 'Content-Type': 'application/json' } }));
}

test.each<[ApiError['kind'], string, number, () => Promise<Response>]>([
  ['server-down', 'three_times', 3, () => Promise.reject(new TypeError('fetch failed'))],
  ['refused', 'once', 1, errorEnvelope(403, 'forbidden host')],
  ['not-found', 'once', 1, errorEnvelope(404, 'not found')],
])('useView__when_a_read_fails_as_%s__then_the_api_is_asked_%s', async (kind, _asksInWords, asks, answer) => {
  const fetchView = vi.fn(answer);
  const source: ViewSource<ViewEnvelope> = {
    key: ['/api/home'],
    load: (signal) => createApiClient({ baseUrl: ORIGIN, fetch: fetchView }).GET('/api/home', { signal }),
  };
  let state: ViewState<ViewEnvelope> | undefined;
  const Reader = defineComponent({ setup: () => { state = useView(source); }, render: () => null });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });  // no back-off between asks
  mount(Reader, { global: { plugins: [[VueQueryPlugin, { queryClient }]] } });

  await vi.waitFor(() => expect(state?.error.value?.kind).toBe(kind));
  expect(fetchView).toHaveBeenCalledTimes(asks);
});

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 0, pr_url_base: null };

function sourceOf(word: string): ViewSource<ViewEnvelope> {
  const envelope = { schema: BUILT_SCHEMA, meta: META, view: { word } };
  return { key: ['/api/probe', word], load: () => Promise.resolve({ data: envelope, response: new Response(null, { status: 200 }) }) };
}

test('useView__when_its_source_changes__then_it_reads_the_new_source', async () => {
  const word = ref('first');
  const held: { view?: () => unknown } = {};
  mount(defineComponent({ setup() { const { view } = useView(computed(() => sourceOf(word.value))); held.view = () => view.value; return () => null; } }),
        { global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }]] } });
  await flushPromises();
  expect(held.view?.()).toEqual({ word: 'first' });

  word.value = 'second';
  await flushPromises();

  expect(held.view?.()).toEqual({ word: 'second' });
});

test('useView__when_an_earlier_key_is_read_again_after_the_source_moved_on__then_it_stores_the_data_of_its_own_source', async () => {
  const word = ref('first');
  const queryClient = new QueryClient();
  mount(defineComponent({ setup() { useView(computed(() => sourceOf(word.value))); return () => null; } }),
        { global: { plugins: [[VueQueryPlugin, { queryClient }]] } });
  await flushPromises();
  word.value = 'second';
  await flushPromises();

  await queryClient.refetchQueries({ queryKey: ['/api/probe', 'first'] });

  expect(queryClient.getQueryData(['/api/probe', 'first'])).toMatchObject({ view: { word: 'first' } });
});
