// The chat panel as the frame and the screens mount it, with the API answered in its place: where it is drawn, what it is bound to,
// what it says when it cannot be used, and what it sends and shows for a turn.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { Router } from 'vue-router';
import App from '../App.vue';
import type { ChatReadReply } from '../api/chat';
import type { PagePlace } from '../owner/ownerOrigin';
import {
  buttonNamed, LOCKED, ok, OWNER_PLACE, paramsSentTo, screenSetup, scriptApi, UNLOCKED, WRITES_ON, type ScriptedReply, type SentCall,
} from '../owner/screenRuns';
import ChatPanel from './ChatPanel.vue';

const CHAT_READ = 'GET /api/owner/chat/{record_id}';
const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const QUESTION_X = 'Q-billing-9101';
const QUESTION_Y = 'Q-billing-9102';
const EARLIER = '<!-- turn 8c1d4e2f6a0b4c3d9e7f1a2b3c4d5e6f -->\n**Owner** · 2026-12-15T09:00:00Z\n\nShall we email invoices?\n\n';

function chatOn(text: string | null, worker: 'alive' | 'missing' = 'alive'): ScriptedReply {
  const conversation = text === null ? null : { path: `conversations/${QUESTION_X}/20261215T090000Z.md`, text, size_bytes: text.length };
  return ok({ chat: 'on', record_id: QUESTION_X, worker, conversation } satisfies ChatReadReply);
}

function recordIdsRead(sent: readonly SentCall[]): readonly string[] {
  return [...new Set(paramsSentTo(sent, CHAT_READ).map((params) => (params as { path: { record_id: string } }).path.record_id))];
}

interface OpenPanel {
  readonly sent: SentCall[];
  readonly router: Router;
  readonly panel: VueWrapper;
}

async function openPanel(place: PagePlace, replies: Readonly<Record<string, ScriptedReply>>, path = `/questions/${QUESTION_X}`): Promise<OpenPanel> {
  const sent = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, ...replies });
  const { router, global } = await screenSetup(path, place);
  const panel = mount(ChatPanel, { global });
  await buttonNamed(panel, 'Chat').trigger('click');
  return { sent, router, panel };
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

test.each(['/', `/questions/${QUESTION_X}`])('chatPanel__when_the_frame_draws_%s__then_one_chat_panel_is_on_the_screen', async (path) => {
  scriptApi({});
  const { global } = await screenSetup(path, OWNER_PLACE);

  const app = mount(App, { global });
  await flushPromises();

  expect(app.findAll('aside[aria-label="Chat"]')).toHaveLength(1);
});

test('chatPanel__when_the_owner_goes_from_one_record_to_another_and_then_to_a_list__then_it_reads_each_record_and_keeps_the_last', async () => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER) });
  await vi.waitFor(() => expect(panel.text()).toContain('Shall we email invoices?'));

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  await router.push('/questions');
  await flushPromises();

  expect([panel.text().includes(QUESTION_Y), recordIdsRead(sent)]).toEqual([true, [QUESTION_X, QUESTION_Y]]);
});

test.each([[1, 'true'], [2, 'false']])('chatPanel__when_toggled_%i_times_and_the_page_reloads__then_it_opens_as_it_was_left', async (clicks, expanded) => {
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: LOCKED });
  const before = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });
  for (let click = 0; click < clicks; click += 1) await before.get('aside > button').trigger('click');
  before.unmount();

  const reloaded = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });

  expect(reloaded.get('aside > button').attributes('aria-expanded')).toBe(expanded);
});
