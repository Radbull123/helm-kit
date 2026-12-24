// The frame as it is mounted: what its own reads put in the top bar.
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { WaitingReply } from './api/resources';
import App from './App.vue';
import { ok, OWNER_PLACE, screenSetup, scriptApi, type ScriptedReply } from './owner/screenRuns';
import { DESIGN_PATH, WAITING_PATH } from './paths';
import { entry, record } from './waiting/waitingFixtures';

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.restoreAllMocks();
});

const WAITING_READ = 'GET /api/waiting';
const REFUSED: ScriptedReply = { status: 503, body: { type: 'about:blank', title: 'Service Unavailable', status: 503, detail: 'the folder escalations cannot be read' } };

test('topBar__when_a_waiting_list_was_read_and_the_next_read_is_refused__then_its_link_no_longer_carries_a_number', async () => {
  const replies: Record<string, ScriptedReply> = {
    [WAITING_READ]: ok({ items: [entry('decision', record('decision', 'D-T-9101'))], unread: [] } satisfies WaitingReply) };
  scriptApi(replies);
  const { global, queryClient } = await screenSetup(DESIGN_PATH, OWNER_PLACE);
  const app = mount(App, { global: { ...global, stubs: { ChatPanel: true, RouterView: true } } });
  const linkText = (): string => app.get(`nav a[href="${WAITING_PATH}"]`).text();
  await vi.waitFor(() => expect(linkText()).toBe('Waiting for you1'));

  replies[WAITING_READ] = REFUSED;
  await queryClient.invalidateQueries();
  await flushPromises();

  expect(linkText()).toBe('Waiting for you');
});
