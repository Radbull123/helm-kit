// The chat panel as the frame and the screens mount it, with the API answered in its place: where it is drawn, what it is bound to,
// what it says when it cannot be used, and what it sends and shows for a turn.
import type { QueryClient } from '@tanstack/vue-query';
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { Router } from 'vue-router';
import App from '../App.vue';
import { chatKey, type ChatMessage, type ChatReadReply, type ChatTurnReply } from '../api/chat';
import { OWNER_SESSION_KEY } from '../api/owner';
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

function chatRead(open: boolean, messages: ChatMessage[] | null, worker: 'alive' | 'missing' = 'alive'): ScriptedReply {
  const conversation = messages === null ? null : { path: `conversations/${QUESTION_X}/20261215T090000Z.md`, size_bytes: 1, messages };
  return ok({ open, record_id: QUESTION_X, worker, conversation } satisfies ChatReadReply);
}

/** The chat the owner started on question X, whatever record the read asks for. */
const openChat = (messages: ChatMessage[] | null): ScriptedReply => chatRead(true, messages);
/** No chat open: the last conversation of the record asked for. */
const notOpen = (messages: ChatMessage[] | null, worker?: 'alive' | 'missing'): ScriptedReply => chatRead(false, messages, worker);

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
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(EARLIER) }, `/${collection}/${firstId}`);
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
  for (let click = 0; click < clicks; click += 1) await before.get('header button').trigger('click');
  before.unmount();

  const reloaded = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });

  expect(reloaded.get('header button').attributes('aria-expanded')).toBe(expanded);
});

test('chatPanel__when_the_browser_blocks_storage__then_the_panel_works_and_is_closed_until_pressed', async () => {
  const blocked = (): never => {
    throw new DOMException('storage is blocked', 'SecurityError');
  };
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked);
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked);
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: LOCKED });

  const panel = mount(ChatPanel, { global: (await screenSetup('/', OWNER_PLACE)).global });
  const closedOnMount = panel.get('header button').attributes('aria-expanded');
  await panel.get('header button').trigger('click');

  expect([closedOnMount, panel.get('header button').attributes('aria-expanded')]).toEqual(['false', 'true']);
});

const CHAT_TURN = 'POST /api/owner/chat/{record_id}/turns';
const CHAT_START = 'POST /api/owner/chat/{record_id}/start';
const CHAT_FINISH = 'POST /api/owner/chat/{record_id}/finish';
const START_LINE = 'Start opens a new conversation about this record, on your own Claude login. Start itself uses nothing of your plan; each message you send does. After Finish no message is sent.';
const NOT_OPEN_DETAIL = 'the chat is not open; press Start to open one';
const NO_WORKER_DETAIL = 'the chat worker is not running; stop the Control Plane and start it again with harness web';
const NO_WORKER = refusedFor(503, 'chat worker', NO_WORKER_DETAIL);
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
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: written.reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));
  written.release();

  await vi.waitFor(() => expect(panel.text()).toContain(ANSWER));
  expect([panel.text().includes(PENDING), composer(panel).value, sentTo(sent, CHAT_TURN)]).toEqual([false, '', [{ csrf: CSRF, text: WORDS }]]);
});

test('chatPanel__when_a_turn_is_in_flight__then_the_words_just_sent_stay_on_the_panel_under_You', async () => {
  const written = heldReply(ok(WRITTEN));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: written.reply });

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
  const { queryClient, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER) });
  await vi.waitFor(() => expect(said(panel)).toHaveLength(1));
  queryClient.setQueryData(chatKey(QUESTION_X), notOpen(EARLIER, 'missing').body);
  await vi.waitFor(() => expect(said(panel)).toEqual([]));
  scrolled.mockClear();

  queryClient.setQueryData(chatKey(QUESTION_X), openChat(EARLIER).body);
  await vi.waitFor(() => expect(said(panel)).toHaveLength(1));
  await flushPromises();

  expect(scrolled.mock.contexts).toEqual([panel.get('article').element]);
});

test.each<[string, ScriptedReply, string, string | null]>([
  ['another turn is running', refusedFor(409, 'turn running', TURN_RUNNING_DETAIL), TURN_RUNNING_DETAIL, null],
  ['memory did not take it', NOT_WRITTEN, NOT_WRITTEN_DETAIL, ANSWER],
])('chatPanel__when_the_turn_is_refused_because_%s__then_it_says_why_and_the_words_are_only_back_in_the_box', async (_case, reply, says, unkept) => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect([panel.get('[role="alert"]').text(), composer(panel).value, said(panel), unkept === null || panel.text().includes(`Not kept: ${unkept}`)])
    .toEqual([says, WORDS, [['You', EARLIER_QUESTION]], true]);
});

test('chatPanel__when_the_turn_may_have_been_written__then_the_alert_is_the_servers_sentence', async () => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: MAY_BE_WRITTEN });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect([panel.get('[role="alert"]').text(), panel.text().includes('Not kept')]).toEqual([MAY_BE_WRITTEN_DETAIL, false]);
});

test.each<[string, ScriptedReply]>([
  ['the server says it may have been written', MAY_BE_WRITTEN],
  ['the server gives no answer', NO_ANSWER],
])('chatPanel__when_the_outcome_of_a_turn_is_unknown_because_%s__then_the_words_are_not_put_back_in_the_box', async (_case, reply) => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect(composer(panel).value).toBe('');
});

test('chatPanel__when_the_turn_may_have_been_written__then_the_conversation_is_read_again', async () => {
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: MAY_BE_WRITTEN });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  const readsBefore = sentTo(sent, CHAT_READ).length;

  await sendWords(panel);

  await vi.waitFor(() => expect(sentTo(sent, CHAT_READ).length).toBeGreaterThan(readsBefore));
});

function inputsDisabled(panel: VueWrapper): boolean[] {
  return [composer(panel).disabled, buttonNamed(panel, 'Send').element.disabled];
}

test('chatPanel__when_a_turn_is_in_flight__then_the_panel_takes_no_input_until_it_is_answered', async () => {
  const held = heldReply(refusedFor(409, 'turn running', TURN_RUNNING_DETAIL));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: held.reply });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));
  const disabledWhileSending = inputsDisabled(panel);
  held.release();

  await vi.waitFor(() => expect(panel.text()).not.toContain(PENDING));
  expect([disabledWhileSending, inputsDisabled(panel)]).toEqual([[true, true], [false, false]]);
});

test('chatPanel__when_the_owner_opens_another_record_while_a_chat_is_open__then_the_panel_keeps_its_record_and_the_words_not_yet_sent', async () => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: ok(WRITTEN) });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  await panel.get('textarea').setValue(WORDS);

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  await flushPromises();
  const kept = [panel.text().includes(`Open chat: ${QUESTION_X}`), said(panel), composer(panel).value];
  await buttonNamed(panel, 'Send').trigger('click');
  await vi.waitFor(() => expect(panel.text()).toContain(ANSWER));

  expect(kept).toEqual([true, [['You', EARLIER_QUESTION]], WORDS]);
  expect(paramsSentTo(sent, CHAT_TURN)).toEqual([{ path: { record_id: QUESTION_X } }]);
});

test('chatPanel__when_the_owner_opens_another_record_and_its_read_is_still_loading__then_the_old_conversation_and_Start_are_gone', async () => {
  const { router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(EARLIER) });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  const held = heldReply(notOpen(null));
  const sentAfterMove = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHAT_READ]: held.reply });

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sentAfterMove)).toEqual([QUESTION_Y]));
  await flushPromises();

  expect([panel.text().includes(EARLIER_QUESTION), panel.text().includes(START_LINE)]).toEqual([false, false]);
  held.release();
});

test('chatPanel__when_Start_was_refused_and_the_owner_opens_another_record__then_its_panel_has_no_alert', async () => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(EARLIER), [CHAT_START]: NO_WORKER });
  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));
  await buttonNamed(panel, 'Start').trigger('click');
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));

  expect(panel.find('[role="alert"]').exists()).toBe(false);
});

const TERMS_ADDRESS = 'https://github.com/Radbull123/helm-kit/blob/main/control_plane/README.md#before-your-first-start';

test('chatPanel__when_no_chat_is_open__then_it_shows_the_last_conversation_what_Start_uses_and_the_terms_and_no_box', async () => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(EARLIER) });

  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));

  expect([said(panel), panel.text().includes("Before your first Start, read Anthropic's terms for this use."), panel.get('a').attributes('href')])
    .toEqual([[['You', EARLIER_QUESTION]], true, TERMS_ADDRESS]);
  expect(panel.find('textarea').exists()).toBe(false);
});

test('chatPanel__when_Start_is_pressed__then_the_box_is_offered_on_an_empty_conversation', async () => {
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(EARLIER), [CHAT_START]: openChat(null) });
  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));

  await buttonNamed(panel, 'Start').trigger('click');
  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));

  expect([sentTo(sent, CHAT_START), said(panel), panel.text().includes('The chat is open. Ask your first question.'), panel.text().includes(START_LINE)])
    .toEqual([[{ csrf: CSRF }], [], true, false]);
});

test('chatPanel__when_Start_is_refused__then_it_says_why_and_offers_Start_again', async () => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: notOpen(null), [CHAT_START]: NO_WORKER });
  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));

  await buttonNamed(panel, 'Start').trigger('click');
  await vi.waitFor(() => expect(panel.find('[role="alert"]').exists()).toBe(true));

  expect([panel.get('[role="alert"]').text(), buttonNamed(panel, 'Start').element.disabled]).toEqual([NO_WORKER_DETAIL, false]);
});

const FINISHED_SENTENCE = 'Finish was pressed before the session answered; this question has no answer';

test('chatPanel__when_Finish_is_pressed_while_a_turn_runs__then_it_says_Finishing_until_the_ended_turn_and_Start_are_shown', async () => {
  const turn = heldReply(ok(WRITTEN));
  const finished = heldReply(notOpen([...EARLIER, { author: 'owner', text: WORDS }, { author: 'session', text: FINISHED_SENTENCE }]));
  const { sent, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER), [CHAT_TURN]: turn.reply, [CHAT_FINISH]: finished.reply });
  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(PENDING));

  await buttonNamed(panel, 'Finish').trigger('click');
  await vi.waitFor(() => expect(panel.text()).toContain('Finishing…'));
  finished.release();

  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));
  expect([sentTo(sent, CHAT_FINISH), panel.text().includes('Finishing…'), panel.text().includes(FINISHED_SENTENCE)]).toEqual([[{ csrf: CSRF }], false, true]);
});

test('chatPanel__when_Finish_is_pressed_with_another_record_on_the_screen__then_the_panel_goes_to_that_record', async () => {
  const { sent, router, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER) });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  await router.push(`/questions/${QUESTION_Y}`);
  await vi.waitFor(() => expect(recordIdsRead(sent)).toEqual([QUESTION_X, QUESTION_Y]));
  await flushPromises();
  const nextRead = heldReply(ok({ open: false, record_id: QUESTION_Y, worker: 'alive',
    conversation: { path: `conversations/${QUESTION_Y}/20261215T090000Z.md`, size_bytes: 1, messages: [{ author: 'owner', text: 'Who signs it?' }] } } satisfies ChatReadReply));
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHAT_FINISH]: notOpen(EARLIER), [CHAT_READ]: nextRead.reply });

  await buttonNamed(panel, 'Finish').trigger('click');
  await vi.waitFor(() => expect(panel.get('header p').text()).toBe(QUESTION_Y));
  const saidBeforeTheNextRead = said(panel);
  nextRead.release();

  await vi.waitFor(() => expect(said(panel)).toEqual([['You', 'Who signs it?']]));
  expect(saidBeforeTheNextRead).toEqual([]);
  expect([panel.text().includes(QUESTION_Y), panel.text().includes(START_LINE)]).toEqual([true, true]);
});

test('chatPanel__when_the_chat_was_finished_in_another_tab__then_a_send_says_so_and_the_words_are_in_the_box_after_Start', async () => {
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER) });
  await vi.waitFor(() => expect(panel.text()).toContain(EARLIER_QUESTION));
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHAT_READ]: notOpen(EARLIER), [CHAT_START]: openChat(null),
    [CHAT_TURN]: refusedFor(409, 'chat not open', NOT_OPEN_DETAIL) });

  await sendWords(panel);
  await vi.waitFor(() => expect(panel.text()).toContain(START_LINE));
  const alert = panel.get('[role="alert"]').text();
  await buttonNamed(panel, 'Start').trigger('click');
  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));

  expect([alert, composer(panel).value]).toEqual([NOT_OPEN_DETAIL, WORDS]);
});

const BARE_CHAT_READ = 'GET /api/owner/chat';
const RECORD_PATH = `/questions/${QUESTION_X}`;

const LOGIN_ENDED = refusedFor(403, 'session');
const SERVER_NOT_ANSWERING = "The Control Plane's server is not answering";
const UNBOUND = ok({ open: false, record_id: null, worker: 'alive', conversation: null } satisfies ChatReadReply);
const WRITES_OFF_PARTS = ['Read-only. Answering here is off', '~/project/.env'];

test.each<[string, PagePlace, ScriptedReply, string, Readonly<Record<string, ScriptedReply>>, readonly string[]]>([
  ['the page is off the owner host', LOOPBACK_PLACE, UNLOCKED, RECORD_PATH, {}, ['http://helm-cp.localhost:18800', 'Open the page there']],
  ['no login is active', OWNER_PLACE, LOCKED, RECORD_PATH, {}, ['harness web unlock']],
  ['the owner writes are off', OWNER_PLACE, LOCKED, RECORD_PATH, { [ACCESS_READ]: WRITES_OFF }, WRITES_OFF_PARTS],
  ['the worker is missing', OWNER_PLACE, UNLOCKED, RECORD_PATH, { [CHAT_READ]: notOpen(EARLIER, 'missing') }, ['start it again with harness web']],
  ['no record is open', OWNER_PLACE, UNLOCKED, '/', { [BARE_CHAT_READ]: UNBOUND }, ['Open a question, escalation or decision to talk about it.']],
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

test('chatPanel__when_the_page_is_locked_while_a_chat_is_open__then_the_head_no_longer_says_it_is_open', async () => {
  const { queryClient, panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: openChat(EARLIER) });
  await vi.waitFor(() => expect(panel.get('header').text()).toContain(`Open chat: ${QUESTION_X}`));

  queryClient.setQueryData(OWNER_SESSION_KEY, LOCKED.body);
  await vi.waitFor(() => expect(panel.text()).toContain('harness web unlock'));

  expect(panel.get('header p').text()).toBe(QUESTION_X);
});

test('chatPanel__when_the_frame_already_says_the_server_is_not_answering__then_the_panel_does_not_say_it_again', async () => {
  const sent = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, 'GET /api/memory': NO_ANSWER, [BARE_CHAT_READ]: NO_ANSWER });
  const { global } = await screenSetup('/', OWNER_PLACE);
  const app = mount(App, { global });
  await buttonNamed(app, 'Chat').trigger('click');
  await vi.waitFor(() => expect(app.text()).toContain(SERVER_NOT_ANSWERING));
  await vi.waitFor(() => expect(sentTo(sent, BARE_CHAT_READ)).toHaveLength(3));  // the read and its two retries
  await flushPromises();

  expect(app.get('aside[aria-label="Chat"]').text()).toBe('Hide chat');
});

test('chatPanel__when_a_send_gets_no_answer_and_the_read_after_it_fails_while_the_frame_says_so__then_no_box_is_drawn_over_the_old_conversation', async () => {
  const replies = { [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, 'GET /api/memory': NO_ANSWER };
  scriptApi({ ...replies, [CHAT_READ]: openChat(EARLIER) });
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
  const held = heldReply(openChat(EARLIER));
  const { panel } = await openPanel(OWNER_PLACE, { [CHAT_READ]: held.reply });
  await flushPromises();
  const composerWhileLoading = panel.find('textarea').exists();

  held.release();

  await vi.waitFor(() => expect(panel.find('textarea').exists()).toBe(true));
  expect(composerWhileLoading).toBe(false);
});
