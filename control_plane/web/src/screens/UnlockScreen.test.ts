import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, type Router } from 'vue-router';
import { afterEach, expect, test, vi } from 'vitest';
import { api, BUILT_SCHEMA } from '../api/client';
import { ownerSessionView, type OwnerSession, type OwnerSessionEnvelope } from '../api/owner';
import Note from '../components/Note.vue';
import { createAppRouter } from '../router';
import UnlockScreen from './UnlockScreen.vue';

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 0, pr_url_base: null };
const OTHER_HOST_UNLOCK_URL = 'http://helm-cp.localhost:18800/owner/unlock';
// As an owner may type it: the server reads letter case and spacing loosely, so the screen sends it as typed.
const TYPED_CODE = '7r2k 9dpa m4qx h1tb';
const FORM_POST = { 'Content-Type': 'application/x-www-form-urlencoded' };

function sessionEnvelope(session: Pick<OwnerSession, 'state'> & Partial<OwnerSession>): OwnerSessionEnvelope {
  return { schema: BUILT_SCHEMA, meta: META, view: { csrf: '', ends_at: '', unlock_url: '', env_file: '', ...session } };
}

function lockedHere(): OwnerSessionEnvelope {
  return sessionEnvelope({ state: 'locked', unlock_url: `${window.location.origin}/owner/unlock` });
}

async function mountUnlock(session: OwnerSessionEnvelope): Promise<{ router: Router; screen: ReturnType<typeof mount> }> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });  // the seeded session is the only read
  queryClient.setQueryData(ownerSessionView.key, session);
  const router = createAppRouter(createMemoryHistory());
  await router.push('/owner/unlock');
  return { router, screen: mount(UnlockScreen, { global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } }) };
}

// openapi-fetch's POST is generic over its path; the stand-in answers one path, so its reply is cast once, here.
function answerPosts(reply: { data?: unknown; error?: unknown; status: number }) {
  return vi.spyOn(api, 'POST').mockResolvedValue({ data: reply.data, error: reply.error, response: new Response(null, { status: reply.status }) } as never);
}

afterEach(() => {
  vi.restoreAllMocks();
});

test('unlock__when_opened_on_another_host__then_it_links_the_owner_host_and_offers_no_form', async () => {
  const { screen } = await mountUnlock(sessionEnvelope({ state: 'locked', unlock_url: OTHER_HOST_UNLOCK_URL }));

  expect(screen.find('form').exists()).toBe(false);
  expect(screen.findAll('a').map((link) => link.attributes('href'))).toEqual([OTHER_HOST_UNLOCK_URL]);
});

test('unlock__when_a_code_is_typed__then_it_travels_in_the_post_body_alone', async () => {
  const post = answerPosts({ data: sessionEnvelope({ state: 'unlocked', csrf: 'token', ends_at: '2026-11-19 09:00 UTC' }), status: 200 });
  const { router, screen } = await mountUnlock(lockedHere());

  await screen.get('input[name="code"]').setValue(TYPED_CODE);
  await screen.get('form').trigger('submit');
  await flushPromises();

  expect(post).toHaveBeenCalledExactlyOnceWith('/api/owner/unlock', { body: { code: TYPED_CODE }, headers: FORM_POST });
  expect([router.currentRoute.value.fullPath, window.location.href].filter((address) => address.includes('7r2k'))).toEqual([]);
});

test.each([
  ['used before', 403, 'refused: used', 'This code was used or has expired: run harness web unlock again.'],
  ['a login is active', 409, 'refused: login active', 'A login is already active. Lock it first, or wait until it ends.'],
  ['not a code', 400, 'refused: malformed', 'That is not an unlock code. A code has 16 letters and digits in four groups, like 7R2K-9DPA-M4QX-H1TB.'],
])('unlock__when_the_code_is_refused_as_%s__then_the_screen_says_what_to_do', async (_case, status, error, sentence) => {
  answerPosts({ error: { schema: BUILT_SCHEMA, error }, status });
  const { screen } = await mountUnlock(lockedHere());

  await screen.get('input[name="code"]').setValue(TYPED_CODE);
  await screen.get('form').trigger('submit');
  await flushPromises();

  expect(screen.getComponent(Note).text()).toBe(sentence);
});
