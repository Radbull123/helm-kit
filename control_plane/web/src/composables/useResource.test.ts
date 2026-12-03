import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
import { expect, test, vi } from 'vitest';
import { createApiClient, type ApiProblem } from '../api/client';
import type { MemoryReply, Resource } from '../api/resources';
import { useResource, type ResourceState } from './useResource';

const ORIGIN = 'http://127.0.0.1:18800';

function problemReply(status: number): () => Promise<Response> {
  const body = JSON.stringify({ type: 'about:blank', title: 'x', status });
  return () => Promise.resolve(new Response(body, { status, headers: { 'Content-Type': 'application/problem+json' } }));
}

test.each<[ApiProblem['kind'], string, number, () => Promise<Response>]>([
  ['server-down', 'three_times', 3, () => Promise.reject(new TypeError('fetch failed'))],
  ['refused', 'once', 1, problemReply(403)],
  ['not-found', 'once', 1, problemReply(404)],
])('useResource__when_a_read_fails_as_%s__then_the_api_is_asked_%s', async (kind, _times, asks, answer) => {
  const fetchReply = vi.fn(answer);
  const client = createApiClient({ baseUrl: ORIGIN, fetch: fetchReply });
  const resource: Resource<MemoryReply> = { key: ['memory', kind], load: (signal) => client.GET('/api/memory', { signal }) };
  let state: ResourceState<MemoryReply> | undefined;
  const Reader = defineComponent({ setup: () => { state = useResource(resource); }, render: () => null });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });  // no back-off between asks
  mount(Reader, { global: { plugins: [[VueQueryPlugin, { queryClient }]] } });

  await vi.waitFor(() => expect(state?.problem.value?.kind).toBe(kind));
  expect(fetchReply).toHaveBeenCalledTimes(asks);
});

test('useResource__when_it_is_not_enabled__then_the_api_is_never_asked', async () => {
  const fetchReply = vi.fn(() => Promise.resolve(new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })));
  const client = createApiClient({ baseUrl: ORIGIN, fetch: fetchReply });
  const resource: Resource<MemoryReply> = { key: ['memory', 'not enabled'], load: (signal) => client.GET('/api/memory', { signal }) };
  let state: ResourceState<MemoryReply> | undefined;
  const Reader = defineComponent({ setup: () => { state = useResource(resource, false); }, render: () => null });
  mount(Reader, { global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }]] } });

  await flushPromises();  // every promise a started read would have queued has run
  expect([fetchReply.mock.calls.length, state?.value.value]).toEqual([0, undefined]);
});
