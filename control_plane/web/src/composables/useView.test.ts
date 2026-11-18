import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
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
