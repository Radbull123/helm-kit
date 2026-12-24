// A record's history at the end of its page: the newest entries, the older ones a press away, and a failed read that says so; and the
// owner's field for a comment: what it posts, and what the page keeps and says after it.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { OWNER_SESSION_KEY, type OwnerComment } from '../api/owner';
import type { ThreadEntry, ThreadPage } from '../api/resources';
import Page from '../components/Page.vue';
import { readTime } from '../frame';
import {
  buttonNamed, CSRF, heldReply, LOCKED, NO_ANSWER, ok, OWNER_PLACE, paramsSentTo, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON,
  WRITTEN_CHANGE, type ScriptedReply,
} from '../owner/screenRuns';
import { reply } from '../record/replyFixtures';
import RecordScreen from '../screens/RecordScreen.vue';

enableAutoUnmount(afterEach);

const RECORD_ID = 'EV-billing-9101';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const BLOCK = 'section[aria-label="Comments"]';
const UNREAD = 'The comments could not be read. Reload the page to try again.';
const NONE_YET = 'No comments yet.';
const SERVER_DOWN_WORDS = 'server is not answering';
const WRITTEN_AT = '2026-12-21T10:14:26Z';
const CRASHED: ScriptedReply = { status: 500, body: { type: 'about:blank', title: 'Internal Server Error', status: 500 } };

function notes(first: number, last: number): ThreadEntry[] {
  return Array.from({ length: last - first + 1 }, (_, index) => ({
    id: `e${first + index}`, at: WRITTEN_AT, author: { kind: 'owner' as const, label: 'Anna' }, entry_kind: 'comment',
    text: `Note ${first + index}`,
  }));
}

const textsOf = (first: number, last: number): string[] => notes(first, last).map((entry) => entry.text);
const shownTexts = (screen: VueWrapper): string[] => screen.findAll(`${BLOCK} article p`).map((text) => text.text());

const SESSION_ENTRY: ThreadEntry = { ...notes(4, 4)[0]!, author: { kind: 'session', label: 'claude-code · 0a1b2c3d' } };
const STATUS_ENTRY: ThreadEntry = { ...notes(5, 5)[0]!, entry_kind: 'status' };
const NEWEST = ok({ total: 23, entries: [SESSION_ENTRY, STATUS_ENTRY, ...notes(6, 23)], older: 'e4' } satisfies ThreadPage);
const OLDER = ok({ total: 23, entries: notes(1, 3), older: null } satisfies ThreadPage);
const EMPTY = ok({ total: 0, entries: [], older: null } satisfies ThreadPage);

function pageReplies(thread: ScriptedReply): Record<string, ScriptedReply> {
  return {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': LOCKED,
    'GET /api/evidence/{record_id}': ok(reply('evidence', {}, { id: RECORD_ID })), [THREAD_READ]: thread,
  };
}

async function opened(replies: Record<string, ScriptedReply>) {
  const sent = scriptApi(replies);
  const { global, queryClient } = await screenSetup(`/evidence/${RECORD_ID}`, OWNER_PLACE);
  const screen = mount(RecordScreen, { props: { collection: 'evidence', id: RECORD_ID }, global });
  return { sent, screen, queryClient };
}

afterEach(() => {
  vi.restoreAllMocks();
});

test('recordComments__when_older_is_pressed__then_the_entries_before_join_above_those_shown', async () => {
  const replies = pageReplies(NEWEST);
  const { sent, screen } = await opened(replies);
  await vi.waitFor(() => buttonNamed(screen, 'Older'));
  const block = screen.get(BLOCK);
  expect([block.get('h2').text(), shownTexts(screen)]).toEqual(['Comments23', textsOf(4, 23)]);
  replies[THREAD_READ] = OLDER;

  await buttonNamed(screen, 'Older').trigger('click');

  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(textsOf(1, 23)));
  const path = { record_id: RECORD_ID };
  expect([paramsSentTo(sent, THREAD_READ), block.findAll('button').length])
    .toEqual([[{ path, query: {} }, { path, query: { before: 'e4' } }], 0]);
});

test('recordComments__when_entries_are_shown__then_only_a_session_s_head_says_session', async () => {
  const { screen } = await opened(pageReplies(NEWEST));
  await vi.waitFor(() => buttonNamed(screen, 'Older'));

  const articles = screen.findAll(`${BLOCK} article`).slice(0, 2);  // the session's, then an owner's status entry

  const heads = articles.map((article) => article.findAll('span').map((part) => part.text()));
  const shownAt = readTime(WRITTEN_AT);  // the reader's own time zone; the format has its own tests
  expect(heads).toEqual([['claude-code · 0a1b2c3d', 'session', shownAt], ['Anna', 'status', shownAt]]);
  expect(articles[1]!.text()).not.toContain('session');
});

test('recordComments__when_a_record_page_is_drawn__then_the_block_is_its_last_element', async () => {
  const { screen } = await opened(pageReplies(NEWEST));

  await vi.waitFor(() => buttonNamed(screen, 'Older'));

  expect(screen.getComponent(Page).element.lastElementChild).toBe(screen.get(BLOCK).element);
});

test('recordComments__when_a_thread_read_fails__then_the_block_says_it_could_not_read_it', async () => {
  const replies = pageReplies(CRASHED);
  const { screen, queryClient } = await opened(replies);
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(UNREAD));
  expect(screen.get(BLOCK).text()).not.toContain(NONE_YET);
  replies[THREAD_READ] = EMPTY;  // the sentence a failed read must not say, seen where it is true
  await queryClient.invalidateQueries();
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(NONE_YET));
  replies[THREAD_READ] = NO_ANSWER;
  await queryClient.invalidateQueries();
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(SERVER_DOWN_WORDS));
  expect(screen.get(BLOCK).text()).not.toContain(NONE_YET);
  replies[THREAD_READ] = NEWEST;
  await queryClient.invalidateQueries();
  await vi.waitFor(() => buttonNamed(screen, 'Older'));
  replies[THREAD_READ] = CRASHED;

  await buttonNamed(screen, 'Older').trigger('click');

  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(UNREAD));
  expect(shownTexts(screen)).toEqual(textsOf(4, 23));
  replies[THREAD_READ] = OLDER;
  await buttonNamed(screen, 'Older').trigger('click');
  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(textsOf(1, 23)));
  expect(screen.get(BLOCK).text()).not.toContain(UNREAD);
});

const SESSION_READ = 'GET /api/owner/session';
const CHANGES = 'POST /api/owner/changes';
const FIELD = `${BLOCK} textarea`;
const WORDS = 'Start with the command line half.\nThe page can wait.';
const OTHER_WORDS = 'Start with the page.';
const WRITTEN = ok(WRITTEN_CHANGE);
const STOPPED = ok({ ...WRITTEN_CHANGE, status: 'stopped' });
const BUSY: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'busy', detail: 'x' } };

async function openedUnlocked(answer: ScriptedReply) {
  const replies = { ...pageReplies(EMPTY), [SESSION_READ]: UNLOCKED, [CHANGES]: answer };
  const { sent, screen, queryClient } = await opened(replies);
  await vi.waitFor(() => buttonNamed(screen, 'Write comment'));
  return { replies, sent, screen, queryClient, field: screen.get<HTMLTextAreaElement>(FIELD), press: () => buttonNamed(screen, 'Write comment').trigger('click') };
}

const shownLine = (screen: VueWrapper): string => screen.get(`${BLOCK} p[aria-live="polite"]`).text();

test('recordComments__when_the_owner_is_locked_out__then_the_entries_show_and_the_field_does_not', async () => {
  const { screen, queryClient } = await opened(pageReplies(NEWEST));

  // Only once the login is read does a page with no field say anything.
  await vi.waitFor(() => expect([queryClient.getQueryState(OWNER_SESSION_KEY)?.status, shownTexts(screen)]).toEqual(['success', textsOf(4, 23)]));
  await flushPromises();

  expect(screen.find(FIELD).exists()).toBe(false);
});

test('recordComments__when_a_comment_is_written__then_one_change_is_posted_and_the_page_shows_it_from_the_next_read', async () => {
  const posted = heldReply(WRITTEN);
  const { replies, sent, screen, field, press } = await openedUnlocked(posted.reply);
  await field.setValue('  Start with\u0001the command line half.\nThe page can wait. ');
  const nextRead = heldReply(ok({ total: 1, entries: [{ ...notes(1, 1)[0]!, text: WORDS }], older: null } satisfies ThreadPage));
  Object.assign(replies, { [THREAD_READ]: nextRead.reply, 'GET /api/settings': heldReply(ok({})).reply });  // the second, a read a comment must not wait for

  await press();
  await press();
  expect([field.attributes('readonly'), field.attributes('disabled')]).toEqual(['', undefined]);  // a disabled field would lose the keyboard focus
  posted.release();
  await vi.waitFor(() => expect(sentTo(sent, THREAD_READ)).toHaveLength(2));
  await flushPromises();
  expect(shownLine(screen)).toBe('');  // nothing is said over the history as it was before the comment
  nextRead.release();

  await vi.waitFor(() => expect([shownLine(screen), shownTexts(screen), field.element.value]).toEqual(['Your comment is written.', [WORDS], '']));
  expect(sentTo(sent, CHANGES)).toEqual([{ kind: 'comment', record_id: RECORD_ID, turn_id: expect.stringMatching(/^[0-9a-f]{32}$/), text: WORDS, csrf: CSRF }]);
  expect(screen.get(BLOCK).text()).toContain('A comment decides nothing');
});

test('recordComments__when_new_words_follow_a_written_comment__then_the_page_no_longer_says_it_is_written', async () => {
  const { replies, screen, queryClient, field, press } = await openedUnlocked(WRITTEN);
  await field.setValue(WORDS);
  await press();
  await vi.waitFor(() => expect(shownLine(screen)).toContain('is written'));
  const said: string[] = [];  // what the page says over words never sent: a draft, one past the limit, one held by an ended login

  for (const words of [OTHER_WORDS, 'a'.repeat(2001), OTHER_WORDS]) {
    await field.setValue(words);
    said.push(shownLine(screen));
  }
  replies[SESSION_READ] = LOCKED;
  await queryClient.invalidateQueries({ queryKey: OWNER_SESSION_KEY });
  await flushPromises();
  said.push(shownLine(screen));

  expect([said.filter((line) => line.includes('is written')), said[0], said[2]]).toEqual([[], '', '']);
  expect([said[1]!.includes('too long to send'), said[3]!.includes('drops these words')]).toEqual([true, true]);
});

test('recordComments__when_words_are_sent_again__then_only_the_same_words_not_yet_written_keep_their_turn_id', async () => {
  const { replies, sent, screen, field, press } = await openedUnlocked(STOPPED);
  // Each line differs from the one before it, so the wait below ends only once this send has settled.
  const sends: readonly (readonly [ScriptedReply, readonly string[], string])[] = [
    [STOPPED, [WORDS], 'may have been written'], [BUSY, [`${WORDS}x`, `${WORDS} `], 'Try again'], [WRITTEN, [OTHER_WORDS], 'is written'],
    [STOPPED, [OTHER_WORDS], 'may have been written'],
  ];
  const left: string[] = [];  // what each send leaves in the field

  for (const [answer, typed, said] of sends) {
    replies[CHANGES] = answer;
    for (const words of typed) await field.setValue(words);
    await press();
    await vi.waitFor(() => expect(shownLine(screen)).toContain(said));
    left.push(field.element.value);
  }

  const comments = sentTo(sent, CHANGES) as readonly OwnerComment[];
  const [first, , edited, repeated] = comments.map((comment) => comment.turn_id);
  expect(comments.map((comment) => [comment.text, comment.turn_id])).toEqual([[WORDS, first], [WORDS, first], [OTHER_WORDS, edited], [OTHER_WORDS, repeated]]);
  expect(new Set([first, edited, repeated]).size).toBe(3);
  expect(left).toEqual([WORDS, `${WORDS} `, '', OTHER_WORDS]);
});

test('recordComments__when_the_login_ends_on_a_comment__then_its_words_stay_and_the_page_says_how_to_go_on', async () => {
  const { replies, screen, field, press } = await openedUnlocked(refusedFor(403, 'session'));
  await field.setValue(WORDS);
  replies[SESSION_READ] = LOCKED;

  await press();

  await vi.waitFor(() => expect([shownLine(screen).includes('Unlock again'), shownLine(screen).includes('leaving this page drops these words'),
    screen.get<HTMLTextAreaElement>(FIELD).element.value, buttonNamed(screen, 'Write comment').attributes('disabled')]).toEqual([true, true, WORDS, '']));
});

test.each(['csrf', 'session'])('recordComments__when_a_comment_is_refused_for_%s_and_the_login_is_live__then_its_words_stay_and_the_page_says_to_send_them', async (reason) => {
  const { screen, field, press } = await openedUnlocked(refusedFor(403, reason));
  await field.setValue(WORDS);

  await press();

  await vi.waitFor(() => expect([shownLine(screen).includes('press Write comment'), /Reload|Unlock/.test(shownLine(screen)), field.element.value,
    buttonNamed(screen, 'Write comment').attributes('disabled')]).toEqual([true, false, WORDS, undefined]));
});

test('recordComments__when_a_comment_is_refused_for_a_gone_login_and_the_login_read_gets_no_answer__then_the_page_does_not_say_it_is_live', async () => {
  const { replies, sent, screen, field, press } = await openedUnlocked(refusedFor(403, 'session'));
  await field.setValue(WORDS);
  const loginRead = heldReply(NO_ANSWER);
  replies[SESSION_READ] = loginRead.reply;
  const readsBefore = sentTo(sent, SESSION_READ).length;

  await press();
  await vi.waitFor(() => expect(shownLine(screen)).toContain('Unlock again'));  // the login read is out: nothing says it is live
  loginRead.release();

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ).length).toBe(readsBefore + 3));  // asked again and twice more, as a read of a server that is down is
  await flushPromises();
  expect([shownLine(screen).includes('live again'), shownLine(screen).includes('Unlock again'), field.element.value]).toEqual([false, true, WORDS]);
});

test('recordComments__when_words_grow_too_long_after_a_send__then_the_page_still_says_what_became_of_it', async () => {
  const { screen, field, press } = await openedUnlocked(STOPPED);
  await field.setValue(WORDS);
  await press();
  await vi.waitFor(() => expect(shownLine(screen)).toContain('may have been written'));

  await field.setValue('a'.repeat(2001));

  expect([shownLine(screen).includes('too long to send'), shownLine(screen).includes('may have been written')]).toEqual([true, true]);
});

const FOUR_BYTES = '😀';  // one character, two UTF-16 units and four bytes, the most a character takes
test.each<[number, boolean]>([[2000, false], [2001, true]])('recordComments__when_a_comment_has_%i_characters_of_four_bytes__then_only_more_than_2000_are_held_whole', async (count, tooLong) => {
  const { sent, screen, field, press } = await openedUnlocked(WRITTEN);
  const words = FOUR_BYTES.repeat(count);

  await field.setValue(words);
  const said = shownLine(screen).includes('too long to send');
  await press();
  await flushPromises();

  expect([said, (sentTo(sent, CHANGES) as readonly OwnerComment[]).map((comment) => comment.text === words)]).toEqual(tooLong ? [true, []] : [false, [true]]);
  if (tooLong) expect(field.element.value).toBe(words);
});
