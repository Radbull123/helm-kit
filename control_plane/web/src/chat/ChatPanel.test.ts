// The chat panel as the frame and the screens mount it, with the API answered in its place: where it is drawn, what it is bound to,
// what it says when it cannot be used, and what it sends and shows for a turn.
import type { QueryClient } from '@tanstack/vue-query';
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { Router } from 'vue-router';
import App from '../App.vue';
import { chatKey, type ChatMessage, type ChatReadReply, type ChatTurnReply } from '../api/chat';
import type { components } from '../api/types.gen';
import type { PagePlace } from '../owner/ownerOrigin';
import {
  buttonNamed, CSRF, heldReply, LOCKED, LOOPBACK_PLACE, NO_ANSWER, ok, OWNER_PLACE, paramsSentTo, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_OFF, WRITES_ON,
  type ScriptedReply,
  type SentCall,
} from '../owner/screenRuns';
import ChatPanel from './ChatPanel.vue';

const CHAT_READ = 'GET /api/owner/chat/{record_id}';
const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const QUESTION_X = 'Q-billing-9101';
const QUESTION_Y = 'Q-billing-9102';
const EARLIER_QUESTION = 'Shall we email invoices?';
const EARLIER: ChatMessage[] = [{ author: 'owner', text: EARLIER_QUESTION }];

function chatOn(messages: ChatMessage[] | null, worker: 'alive' | 'missing' = 'alive'): ScriptedReply {
  const conversation = messages === null ? null : { path: `conversations/${QUESTION_X}/20261215T090000Z.md`, size_bytes: 1, messages };
  return ok({ chat: 'on', record_id: QUESTION_X, worker, conversation } satisfies ChatReadReply);
}

function recordIdsRead(sent: readonly SentCall[]): readonly string[] {
  return [...new Set(paramsSentTo(sent, CHAT_READ).map((params) => (params as { path: { record_id: string } }).path.record_id))];
}

interface OpenPanel {
  readonly sent: SentCall[];
  readonly router: Router;
  readonly queryClient: QueryClient;
  readonly panel: VueWrapper;
}

async function openPanel(place: PagePlace, replies: Readonly<Record<string, ScriptedReply>>, path = `/questions/${QUESTION_X}`): Promise<OpenPanel> {
  const sent = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, ...replies });
  const { router, queryClient, global } = await screenSetup(path, place);
  const panel = mount(ChatPanel, { global });
  await buttonNamed(panel, 'Chat').trigger('click');
  return { sent, router, queryClient, panel };
}

// jsdom draws nothing, so it has no scrollIntoView; where the panel lands is asked of a real browser, in test_chat_screen.py.
Element.prototype.scrollIntoView = () => undefined;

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

const ESCALATION_X = 'E-billing-9201';
const ESCALATION_Y = 'E-billing-9202';
const DECISION_X = 'D-billing-9301';
const DECISION_Y = 'D-billing-9302';

test.each<[string, string, string, string, string]>([
  ['question', 'questions', QUESTION_X, QUESTION_Y, '/questions'],
  ['escalation', 'escalations', ESCALATION_X, ESCALATION_Y, '/waiting'],
  ['decision', 'decisions', DECISION_X, DECISION_Y, '/decisions'],
])('chatPanel__when_the_owner_goes_from_one_%s_to_another_and_then_to_a_list__then_it_reads_each_record_and_keeps_the_last', async (_kind, collection, firstId, secondId, listPath) => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER) }, `/${collection}/${firstId}`);
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));

  await router.push(`/${collection}/${secondId}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([firstId, secondId]));
  await router.push(listPath);
  await flushPromises();

  expect([panel.text().includes(secondId), recordIdsRead(sent)]).toEqual([true, [firstId, secondId]]);
});

test.each([[1, 'true'], [2, 'false']])('chatPanel__when_toggled_%i_times_and_the_page_reloads__then_it_opens_as_it_was_left', async (clicks, expanded) => {
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: LOCKED });
  const before = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });
  for (let click = 0; click < clicks; click += 1) await before.get('header > button').trigger('click');
  before.unmount();

  const reloaded = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });

  expect(reloaded.get('header > button').attributes('aria-expanded')).toBe(expanded);
});

test('chatPanel__when_the_browser_blocks_storage__then_the_panel_works_and_is_closed_until_pressed', async () => {
  const blocked = (): never => {
    throw new DOMException('storage is blocked', 'SecurityError');
  };
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked);
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked);
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: LOCKED });

  const panel = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });
  const closedOnMount = panel.get('header > button').attributes('aria-expanded');
  await panel.get('header > button').trigger('click');

  expect([closedOnMount, panel.get('header > button').attributes('aria-expanded')]).toEqual(['false', 'true']);
});

const CHAT_TURN = 'POST /api/owner/chat/{record_id}/turns';
const WORDS = 'And the unpaid ones?';
const ANSWER = 'Only after a reminder.';
const PENDING = 'The session is answering';
const WRITTEN = {
  turn_id: '3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7', status: 'answered', reason: null, commit: 'c0ffee1',
  conversation: { path: `conversations/${QUESTION_X}/20261215T090000Z.md`, size_bytes: 1,
    messages: [...EARLIER, { author: 'owner', text: WORDS }, { author: 'session', text: ANSWER }] },
} satisfies ChatTurnReply;
const TURN_RUNNING_DETAIL = 'another turn of this chat is still running; send this one when its answer is in';
const NOT_WRITTEN_DETAIL = 'not written: no record Q-billing-9101 in the memory; nothing was kept, send it again';
const NOT_WRITTEN: ScriptedReply = {
  status: 502,
  body: { type: 'about:blank', title: 'Bad Gateway', status: 502, reason: 'not written', detail: NOT_WRITTEN_DETAIL, reply: ANSWER } satisfies components['schemas']['Problem'],
};
const MAY_BE_WRITTEN_DETAIL = "this turn may have been written: memory did not answer; open this record's page to see what memory holds before you send it again";
const MAY_BE_WRITTEN: ScriptedReply = {
  status: 502,
  body: { type: 'about:blank', title: 'Bad Gateway', status: 502, detail: MAY_BE_WRITTEN_DETAIL } satisfies components['schemas']['Problem'],
};

/** Each message drawn on the panel: the label over it, then its words. */
function said(panel: VueWrapper): readonly (readonly string[])[] {
  return panel.findAll('article').map((message) => message.findAll('p').map((line) => line.text()));
}

function composer(panel: VueWrapper): HTMLTextAreaElement {
  return panel.get('textarea').element as HTMLTextAreaElement;
}

async function sendWords(panel: VueWrapper): Promise<void> {
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  await panel.get('textarea').setValue(WORDS);
  await buttonNamed(panel, 'Send').trigger('click');
}

test('chatPanel__when_a_turn_is_sent__then_a_pending_line_shows_until_the_conversation_memory_wrote_replaces_it', async () => {
  const written = heldReply(ok(WRITTEN));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: written.reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));
  written.release();

  await vi.waitFor(() => expect(panel.text()).toContain(ANSWER));
  expect([panel.text().includes(PENDING), composer(panel).value]).toEqual([false, '']);
});

test('chatPanel__when_a_turn_is_in_flight__then_the_words_just_sent_stay_on_the_panel_under_You', async () => {
  const written = heldReply(ok(WRITTEN));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: written.reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));
  const inFlight = said(panel);
  written.release();
  await vi.waitFor(() => expect(panel.text()).toContain(ANSWER));

  const asked = [['You', EARLIER_QUESTION], ['You', WORDS]];
  expect([inFlight, said(panel)]).toEqual([asked, [...asked, ['The session', ANSWER]]]);
});

test('chatPanel__when_a_blocker_line_gives_way_to_the_same_conversation__then_the_newest_message_is_brought_into_view_again', async () => {
  const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
  const { queryClient, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER) });
  await vi.waitFor(() => expect(said(panel)).toHaveLength(1));
  queryClient.setQueryData(chatKey(QUESTION_X), chatOn(EARLIER, 'missing').body);
  await vi.waitFor(() => expect(said(panel)).toEqual([]));
  scrolled.mockClear();

  queryClient.setQueryData(chatKey(QUESTION_X), chatOn(EARLIER).body);
  await vi.waitFor(() => expect(said(panel)).toHaveLength(1));
  await flushPromises();

  expect(scrolled.mock.contexts).toEqual([panel.get('article').element]);
});

test.each<[string, ScriptedReply, string, string | null]>([
  ['another turn is running', refusedFor(409, 'turn running', TURN_RUNNING_DETAIL), TURN_RUNNING_DETAIL, null],
  ['memory did not take it', NOT_WRITTEN, NOT_WRITTEN_DETAIL, ANSWER],
])('chatPanel__when_the_turn_is_refused_because_%s__then_it_says_why_and_the_words_are_only_back_in_the_box', async (_case, reply, says, unkept) => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect([panel.get('[role="alert"]').text(), composer(panel).value, said(panel), unkept === null || panel.text().includes(`Not kept: ${unkept}`)])
    .toEqual([says, WORDS, [['You', EARLIER_QUESTION]], true]);
});

test('chatPanel__when_the_turn_may_have_been_written__then_the_alert_is_the_servers_sentence', async () => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: MAY_BE_WRITTEN });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect([panel.get('[role="alert"]').text(), panel.text().includes('Not kept')]).toEqual([MAY_BE_WRITTEN_DETAIL, false]);
});

test.each<[string, ScriptedReply]>([
  ['the server says it may have been written', MAY_BE_WRITTEN],
  ['the server gives no answer', NO_ANSWER],
])('chatPanel__when_the_outcome_of_a_turn_is_unknown_because_%s__then_the_words_are_not_put_back_in_the_box', async (_case, reply) => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect(composer(panel).value).toBe('');
});

test('chatPanel__when_the_turn_may_have_been_written__then_the_conversation_is_read_again', async () => {
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: MAY_BE_WRITTEN });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  const readsBefore = sentTo(sent, CHAT_READ).length;

  await sendWords(panel);

  await vi.waitFor(() => expect(sentTo(sent, CHAT_READ).length).toBeGreaterThan(readsBefore));
});

function inputsDisabled(panel: VueWrapper): boolean[] {
  return [composer(panel).disabled, buttonNamed(panel, 'Send').element.disabled, buttonNamed(panel, 'New conversation').element.disabled];
}

test('chatPanel__when_a_turn_is_in_flight__then_the_panel_takes_no_input_until_it_is_answered', async () => {
  const held = heldReply(refusedFor(409, 'turn running', TURN_RUNNING_DETAIL));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: held.reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));
  const disabledWhileSending = inputsDisabled(panel);
  held.release();

  await vi.waitFor(() => expect(panel.text()).not.toContain(PENDING));
  expect([disabledWhileSending, inputsDisabled(panel)]).toEqual([[true, true, true], [false, false, false]]);
});

test('chatPanel__when_the_record_changes_while_a_turn_is_in_flight__then_a_refusal_leaves_the_other_records_panel_alone', async () => {
  const held = heldReply(refusedFor(409, 'turn running', TURN_RUNNING_DETAIL));
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: held.reply });
  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  held.release();

  await vi.waitFor(() => expect(panel.text()).not.toContain(PENDING));
  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));
  expect([panel.find('[role="alert"]').exists(), composer(panel).value]).toEqual([false, '']);
});

/** Opens record Y, whose read answers with no conversation, and waits until its panel is drawn in place of X's. */
async function openAnsweredRecordY(router: Router, panel: VueWrapper): Promise<void> {
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHAT_READ]: chatOn(null) });
  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(panel.text()).not.toContain(EARLIER_QUESTION));
  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));
}

test('chatPanel__when_a_turn_is_in_flight_and_the_owner_opens_another_record__then_its_panel_names_the_record_being_answered_and_draws_none_of_that_turn', async () => {
  const held = heldReply(refusedFor(409, 'turn running', TURN_RUNNING_DETAIL));
  const { router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: held.reply });
  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));

  await openAnsweredRecordY(router, panel);

  expect([panel.text().includes(PENDING), panel.text().includes(`still answering on ${QUESTION_X}`), said(panel)]).toEqual([false, true, []]);
  held.release();
});

test('chatPanel__when_the_owner_opens_another_record_and_its_read_is_still_loading__then_the_old_conversation_and_composer_are_gone', async () => {
  const { router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER) });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  const held = heldReply(chatOn(null));
  const sentAfterMove = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHAT_READ]: held.reply });

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sentAfterMove)).toEqual([QUESTION_Y]));
  await flushPromises();

  expect([panel.text().includes(EARLIER_QUESTION), panel.find('textarea').exists()]).toEqual([false, false]);
  held.release();
});

test('chatPanel__when_a_refusal_landed_and_the_owner_opens_another_record__then_its_panel_has_no_alert_no_unkept_reply_and_an_empty_box', async () => {
  const { router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: NOT_WRITTEN });
  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  await openAnsweredRecordY(router, panel);

  expect([panel.find('[role="alert"]').exists(), panel.text().includes('Not kept'), composer(panel).value]).toEqual([false, false, '']);
});

const CHAT_SWITCH_READ = 'GET /api/owner/chat';
const RECORD_PATH = `/questions/${QUESTION_X}`;
const SETTINGS_FILE = '/home/owner/project/.harness/state/harness-web.json';
const CHAT_OFF = ok({ chat: 'off', turn_on: '"chat": "on"', settings_file: SETTINGS_FILE } satisfies ChatReadReply);
const OFF_LINE_PARTS = ['"chat": "on"', SETTINGS_FILE, 'start harness web again'];

const LOGIN_ENDED = refusedFor(403, 'session');
const SERVER_NOT_ANSWERING = "The Control Plane's server is not answering";
const UNBOUND_ON = ok({ chat: 'on', record_id: null, worker: 'alive', conversation: null } satisfies ChatReadReply);
const WRITES_OFF_PARTS = ['Read-only. Answering here is off', '~/project/.env'];

test.each<[string, PagePlace, ScriptedReply, string, Readonly<Record<string, ScriptedReply>>, readonly string[]]>([
  ['the page is off the owner host', LOOPBACK_PLACE, UNLOCKED, RECORD_PATH, {}, ['http://helm-cp.localhost:18800', 'Open the page there']],
  ['no login is active', OWNER_PLACE, LOCKED, RECORD_PATH, {}, ['harness web unlock']],
  ['the owner writes are off', OWNER_PLACE, LOCKED, RECORD_PATH, { [ACCESS_READ]: WRITES_OFF }, WRITES_OFF_PARTS],
  ['the worker is missing', OWNER_PLACE, UNLOCKED, RECORD_PATH, { [CHAT_READ]: chatOn(EARLIER, 'missing') }, ['start it again with harness web']],
  ['the chat is off and a record is open', OWNER_PLACE, UNLOCKED, RECORD_PATH, { [CHAT_READ]: CHAT_OFF }, OFF_LINE_PARTS],
  ['the chat is off and no record is open', OWNER_PLACE, UNLOCKED, '/', { [CHAT_SWITCH_READ]: CHAT_OFF }, OFF_LINE_PARTS],
  ['no record is open and the chat is on', OWNER_PLACE, UNLOCKED, '/', { [CHAT_SWITCH_READ]: UNBOUND_ON }, ['Open a question, escalation or decision to talk about it.']],
  ['the chat read is refused because the login ended', OWNER_PLACE, UNLOCKED, RECORD_PATH, { [CHAT_READ]: LOGIN_ENDED }, ['owner login has ended']],
  ['the chat read gets no answer', OWNER_PLACE, UNLOCKED, RECORD_PATH, { [CHAT_READ]: NO_ANSWER }, [SERVER_NOT_ANSWERING]],
])('chatPanel__when_%s__then_it_says_why_and_how_and_offers_no_composer', async (_case, place, session, path, replies, says) => {
  const { panel } = await openPanel(place, { [SESSION_READ]: session, ...replies }, path);

  await vi.waitFor(() => expect(says.every((part) => panel.text().includes(part))).toBe(true));

  expect(panel.find('textarea').exists()).toBe(false);
});

test('chatPanel__when_the_chat_read_is_refused_because_the_login_ended__then_the_login_is_read_again', async () => {
  const { sent } = await openPanel(OWNER_PLACE, { [CHAT_READ]: LOGIN_ENDED });
  await vi.waitFor(() => expect(sentTo(sent, CHAT_READ)).toHaveLength(1));

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ).length).toBeGreaterThan(1));
});

test('chatPanel__when_the_frame_already_says_the_server_is_not_answering__then_the_panel_does_not_say_it_again', async () => {
  const sent = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, 'GET /api/memory': NO_ANSWER, [CHAT_SWITCH_READ]: NO_ANSWER });
  const { global } = await screenSetup('/', OWNER_PLACE);
  const app = mount(App, { global });
  await buttonNamed(app, 'Chat').trigger('click');
  await vi.waitFor(() => expect(app.text()).toContain(SERVER_NOT_ANSWERING));
  await vi.waitFor(() => expect(sentTo(sent, CHAT_SWITCH_READ)).toHaveLength(3));  // the read and its two retries
  await flushPromises();

  expect(app.get('aside[aria-label="Chat"]').text()).toBe('Close chat');
});

test('chatPanel__when_a_send_gets_no_answer_and_the_read_after_it_fails_while_the_frame_says_so__then_no_box_is_drawn_over_the_old_conversation', async () => {
  const replies = { [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, 'GET /api/memory': NO_ANSWER };
  scriptApi({ ...replies, [CHAT_READ]: chatOn(EARLIER) });
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const app = mount(App, { global });
  await buttonNamed(app, 'Chat').trigger('click');
  await vi.waitFor(() => expect(app.text()).toContain(EARLIER_QUESTION));
  const sent = scriptApi({ ...replies, [CHAT_READ]: NO_ANSWER, [CHAT_TURN]: NO_ANSWER });

  await app.get('aside textarea').setValue(WORDS);
  await buttonNamed(app, 'Send').trigger('click');
  await vi.waitFor(() => expect(sentTo(sent, CHAT_READ)).toHaveLength(3));  // the re-read and its two retries
  await flushPromises();

  expect(app.get('aside[aria-label="Chat"]').find('textarea').exists()).toBe(false);
});

test('chatPanel__when_the_chat_read_is_still_loading__then_no_composer_is_drawn_until_it_answers', async () => {
  const held = heldReply(chatOn(EARLIER));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: held.reply });
  await flushPromises();
  const composerWhileLoading = panel.find('textarea').exists();

  held.release();

  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));
  expect(composerWhileLoading).toBe(false);
});

test.each<[string, ChatMessage[] | null, boolean, boolean]>([
  ['the record has no conversation', null, false, true],
  ['the owner pressed New conversation', EARLIER, true, true],
  ['a conversation goes on', EARLIER, false, false],
])('chatPanel__when_%s__then_the_turn_says_whether_it_starts_a_new_conversation', async (_case, conversation, pressNew, startsNew) => {
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(conversation), [CHAT_TURN]: ok(WRITTEN) });
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X]));
  await flushPromises();

  if (pressNew) await buttonNamed(panel, 'New conversation').trigger('click');
  await panel.get('textarea').setValue(WORDS);
  await buttonNamed(panel, 'Send').trigger('click');
  await vi.waitFor(() => expect(sentTo(sent, CHAT_TURN)).toHaveLength(1));

  expect(sentTo(sent, CHAT_TURN)).toEqual([{ csrf: CSRF, text: WORDS, new: startsNew }]);
});

test('chatPanel__when_New_conversation_is_pressed_and_the_owner_moves_to_another_record__then_the_next_turn_does_not_start_one', async () => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: ok(WRITTEN) });
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X]));
  await flushPromises();
  await buttonNamed(panel, 'New conversation').trigger('click');

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  await flushPromises();
  await panel.get('textarea').setValue(WORDS);
  await buttonNamed(panel, 'Send').trigger('click');
  await vi.waitFor(() => expect(sentTo(sent, CHAT_TURN)).toHaveLength(1));

  expect(sentTo(sent, CHAT_TURN)).toEqual([{ csrf: CSRF, text: WORDS, new: false }]);
});

test('chatPanel__when_New_conversation_is_pressed_and_a_turn_is_kept__then_the_next_turn_goes_on_the_conversation', async () => {
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: chatOn(EARLIER), [CHAT_TURN]: ok(WRITTEN) });
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X]));
  await flushPromises();
  await buttonNamed(panel, 'New conversation').trigger('click');

  await panel.get('textarea').setValue(WORDS);
  await buttonNamed(panel, 'Send').trigger('click');
  await vi.waitFor(() => expect(panel.text()).toContain(ANSWER));
  await panel.get('textarea').setValue(WORDS);
  await buttonNamed(panel, 'Send').trigger('click');
  await vi.waitFor(() => expect(sentTo(sent, CHAT_TURN)).toHaveLength(2));

  expect(sentTo(sent, CHAT_TURN).map((turn) => (turn as { new: boolean }).new)).toEqual([true, false]);
});
