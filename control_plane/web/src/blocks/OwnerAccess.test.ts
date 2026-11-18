import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { afterEach, expect, test, vi } from 'vitest';
import { api, BUILT_SCHEMA } from '../api/client';
import { ownerSessionView } from '../api/owner';
import { createAppRouter } from '../router';
import OwnerAccess from './OwnerAccess.vue';

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 0, pr_url_base: null };
const UNLOCK_URL = 'http://helm-cp.localhost:18800/owner/unlock';
const FORM_POST = { 'Content-Type': 'application/x-www-form-urlencoded' };

afterEach(() => {
  vi.restoreAllMocks();
});

test('ownerAccess__when_the_owner_locks__then_the_line_offers_the_unlock_address', async () => {
  const locked = { schema: BUILT_SCHEMA, meta: META, view: { state: 'locked', csrf: '', ends_at: '', unlock_url: UNLOCK_URL, env_file: '' } };
  // openapi-fetch's POST is generic over its path; the stand-in answers one path, so its reply is cast once, here.
  const post = vi.spyOn(api, 'POST').mockResolvedValue({ data: locked, response: new Response(null, { status: 200 }) } as never);
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, { schema: BUILT_SCHEMA, meta: META,
    view: { state: 'unlocked', csrf: 'token', ends_at: '2026-11-19 09:00 UTC', unlock_url: '', env_file: '' } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/waiting');
  const line = mount(OwnerAccess, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });

  await line.get('button').trigger('click');
  await flushPromises();

  expect(post).toHaveBeenCalledExactlyOnceWith('/api/owner/lock', { body: { csrf: 'token' }, headers: FORM_POST });
  expect(line.findAll('a').map((link) => link.attributes('href'))).toEqual([UNLOCK_URL]);
});

test('ownerAccess__when_there_is_no_owner_key__then_it_is_read_only_naming_the_key_and_its_file', async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, { schema: BUILT_SCHEMA, meta: META,
    view: { state: 'off', csrf: '', ends_at: '', unlock_url: '', env_file: '~/project/.env' } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/waiting');

  const line = mount(OwnerAccess, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });

  expect(['Read-only', 'HELM_CONTROL_PLANE_ENCRYPTION_KEY', '~/project/.env'].filter((part) => !line.text().includes(part))).toEqual([]);
  expect(line.find('button').exists()).toBe(false);
});
