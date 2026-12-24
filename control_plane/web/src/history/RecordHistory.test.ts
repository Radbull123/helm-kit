// A record's history under its Details: the newest entries, the older ones a press away, steps folded, and a failed read that says so; whose
// turn it is; and Post, the owner's field for a comment: what it posts, and what the page keeps and says after it.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { OWNER_SESSION_KEY, type OwnerComment } from '../api/owner';
import type { RecordReply, ThreadEntry, Turn } from '../api/resources';
import { readTime } from '../frame';
import {
  buttonNamed, CSRF, heldReply, LOCKED, NO_ANSWER, ok, OWNER_PLACE, paramsSentTo, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON,
  WRITTEN_CHANGE, type ScriptedReply,
} from '../owner/screenRuns';
import RecordTurn from '../record/RecordTurn.vue';
import { relatedRecord, reply } from '../record/replyFixtures';
import RecordScreen from '../screens/RecordScreen.vue';
import { threadEntry, threadPage } from './threadFixtures';

enableAutoUnmount(afterEach);

const RECORD_ID = 'EV-billing-9101';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const BLOCK = 'section[aria-label="History"]';
const UNREAD = 'The history could not be read. Reload the page to try again.';
const NONE_YET = 'Nothing has happened here yet.';
const SERVER_DOWN_WORDS = 'server is not answering';
const WRITTEN_AT = '2026-12-21T10:14:26Z';
const CRASHED: ScriptedReply = { status: 500, body: { type: 'about:blank', title: 'Internal Server Error', status: 500 } };

function notes(first: number, last: number): ThreadEntry[] {
  return Array.from({ length: last - first + 1 }, (_, index) => threadEntry(`e${first + index}`));
}

const textsOf = (first: number, last: number): string[] => notes(first, last).map((entry) => entry.text);
const shownTexts = (screen: VueWrapper): string[] => screen.findAll(`${BLOCK} li p`).map((text) => text.text());

const NEWEST = ok(threadPage(notes(4, 23), { total: 23, older: 'e4' }));
const OLDER = ok(threadPage(notes(1, 3), { total: 23 }));
const EMPTY = ok(threadPage());
const EARLIER = '3 earlier entries';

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

test('recordHistory__when_older_is_pressed__then_the_entries_before_join_above_those_shown', async () => {
  const replies = pageReplies(NEWEST);
  const { sent, screen } = await opened(replies);
  await vi.waitFor(() => buttonNamed(screen, EARLIER));
  const block = screen.get(BLOCK);
  expect([block.get('h2').text(), shownTexts(screen)]).toEqual(['History23', textsOf(4, 23)]);
  replies[THREAD_READ] = OLDER;

  await buttonNamed(screen, EARLIER).trigger('click');

  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(textsOf(1, 23)));
  const path = { record_id: RECORD_ID };
  expect([paramsSentTo(sent, THREAD_READ), block.findAll('button').length])
    .toEqual([[{ path, query: {} }, { path, query: { before: 'e4' } }], 0]);
});

const AGENT = { kind: 'session', label: 'claude-code · 0a1b2c3d', agent: true } as const;
const OTHER_AGENT = { kind: 'session', label: 'claude-code · 9f8e7d6c', agent: true } as const;
const step = (id: string, author: ThreadEntry['author'] = AGENT): ThreadEntry => threadEntry(id, { author, entry_kind: 'step' });

/** The history's rows as read: the words of each row's parts in order, without its time, which has its own tests. */
function rowsOn(screen: VueWrapper): readonly string[] {
  return screen.findAll(`${BLOCK} > ol > li`).map((row) => {
    const texts: string[] = [];
    const walker = document.createTreeWalker(row.element, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) texts.push(walker.currentNode.textContent?.trim() ?? '');
    return texts.filter((text) => text !== '' && text !== readTime(WRITTEN_AT)).join(' ');
  });
}

async function openedWith(entries: readonly ThreadEntry[], rest: Parameters<typeof threadPage>[1] = {}, related: RecordReply['related'] = []) {
  scriptApi({ ...pageReplies(ok(threadPage(entries, rest))), 'GET /api/evidence/{record_id}': ok(reply('evidence', {}, { id: RECORD_ID, related })), 'GET /api/settings': ok({ pr_url_base: 'https://code.example/pull/', pr_repo_name: '' }) });
  const { global } = await screenSetup(`/evidence/${RECORD_ID}`, OWNER_PLACE);
  const screen = mount(RecordScreen, { props: { collection: 'evidence', id: RECORD_ID }, global });
  await vi.waitFor(() => expect(screen.findAll(`${BLOCK} li`).length).toBeGreaterThan(0));
  return screen;
}

test('recordHistory__when_steps_stand_side_by_side__then_one_author_s_are_one_closed_row_and_nothing_else_is_folded', async () => {
  const screen = await openedWith([step('s1'), step('s2'), step('s3', OTHER_AGENT), threadEntry('q1', { author: AGENT, entry_kind: 'question' }),
    threadEntry('x1', { author: AGENT, entry_kind: 'error' }), threadEntry('r1', { author: AGENT, entry_kind: 'result' }), step('s4')]);

  const folds = screen.findAll<HTMLDetailsElement>(`${BLOCK} details`);
  expect(folds.map((fold) => [fold.get('summary').text(), fold.element.open, fold.findAll('li').map((item) => item.text())])).toEqual([
    ['Agent · claude-code · 0a1b2c3d · 2 steps', false, ['Note s1', 'Note s2']], ['Agent · claude-code · 9f8e7d6c · 1 step', false, ['Note s3']],
    ['Agent · claude-code · 0a1b2c3d · 1 step', false, ['Note s4']]]);
  expect(shownTexts(screen)).toEqual(['Note q1', 'Note x1', 'Note r1']);
});

test('recordHistory__when_an_entry_says_more_than_words__then_its_row_says_who_and_what', async () => {
  const screen = await openedWith([
    threadEntry('c1'), threadEntry('p1', { author: AGENT, entry_kind: 'reply' }), threadEntry('t1', { entry_kind: 'status', text: 'x', before: 'answered', after: 'open' }),
    threadEntry('t2', { author: AGENT, entry_kind: 'status', text: 'pending → in_progress' }),
    threadEntry('a1', { entry_kind: 'answer', picked: { letter: 'A', text: 'By post' }, decision: 'D-T-9201' }),
    threadEntry('v1', { entry_kind: 'verdict', verdict: 'reject', decision: 'D-T-9202' }), threadEntry('u1', { author: AGENT, entry_kind: 'a kind nobody knows' }),
    threadEntry('a2', { author: { kind: 'session', label: 'Mia · written by claude-code', agent: false }, entry_kind: 'answer', decision: 'D-T-9203' }),  // in doubt, so no pick
    threadEntry('chat:20261221T101426Z', { entry_kind: 'chat', text: 'How it is sent' }),
    threadEntry('n1', { author: { kind: 'session', label: 'Anna', agent: true } })]);  // a session may take the owner's own name

  expect(rowsOn(screen)).toEqual(['Anna Note c1', 'Agent claude-code · 0a1b2c3d reply Note p1', 'Anna answered → open',
    'Agent claude-code · 0a1b2c3d pending → in_progress', 'Anna answer D-T-9201 A. By post Note a1', 'Anna verdict reject D-T-9202 Note v1',
    'Agent claude-code · 0a1b2c3d a kind nobody knows Note u1', 'Mia · written by claude-code answer D-T-9203 Note a2', 'Anna chat How it is sent', 'Agent Anna Note n1']);
  const isOwnersLook = screen.findAll(`${BLOCK} > ol > li`).map((row) => row.classes('border-accent'));
  expect(isOwnersLook).toEqual([true, false, false, false, true, true, false, false, true, false]);
});

test('recordHistory__when_words_name_a_record_or_a_pr__then_those_are_links_and_markup_stays_text', async () => {
  const text = 'See D-T-9201 and #41, <b>not</b> D-T-9299.';
  const screen = await openedWith([threadEntry('c1', { text })], { mentions: [{ kind: 'decision', id: 'D-T-9201' }] });

  const words = screen.get(`${BLOCK} li p`);
  await vi.waitFor(() => expect(words.findAll('a').map((link) => [link.text(), link.attributes('href')]))
    .toEqual([['D-T-9201', '/decisions/D-T-9201'], ['#41', 'https://code.example/pull/41']]));
  expect([words.text(), words.find('b').exists()]).toEqual([text, false]);
});

test.each<[string, Turn, string]>([
  ['the owner s', { whose: 'owner', record: RECORD_ID, entry: null, problem: null }, 'waits for you'],
  ['the agent s', { whose: 'agent', record: RECORD_ID, entry: null, problem: null }, 'waits for the agent'],
  ['nobody s', { whose: 'nobody', record: RECORD_ID, entry: null, problem: null }, "nobody's turn"],
  ['the owner s for another record', { whose: 'owner', record: 'E-9001', entry: null, problem: null }, 'waits for you because of E-9001'],
  ['not certain', { whose: 'owner', record: RECORD_ID, entry: null, problem: 'E-9001.md cannot be read' }, 'waits for you Not certain whose turn it is: E-9001.md cannot be read'],
  ['not to be told', { whose: 'nobody', record: RECORD_ID, entry: null, problem: 'x is no state' }, 'Cannot tell whose turn it is: x is no state'],
])('recordTurn__when_the_turn_is_%s__then_the_state_row_says_so', async (_case, turn, said) => {
  const screen = await openedWith([threadEntry('c1')], { turn }, [{ ...relatedRecord('escalations', 'E-9001', null), kind: 'escalation' }]);

  expect(screen.getComponent(RecordTurn).findAll('span').map((part) => part.text()).join(' ')).toBe(said);
  expect(screen.getComponent(RecordTurn).findAll('a').map((link) => link.attributes('href'))).toEqual(turn.record === 'E-9001' ? ['/escalations/E-9001'] : []);
});

test('recordHistory__when_a_record_page_is_drawn__then_the_history_stands_directly_under_details', async () => {
  const { screen } = await opened(pageReplies(NEWEST));

  await vi.waitFor(() => buttonNamed(screen, EARLIER));

  const above = screen.get(BLOCK).element.previousElementSibling;
  expect([above?.tagName, above?.querySelector('summary')?.textContent?.startsWith('Details')]).toEqual(['DETAILS', true]);
});

test('recordHistory__when_a_thread_read_fails__then_the_block_says_it_could_not_read_it', async () => {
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
  await vi.waitFor(() => buttonNamed(screen, EARLIER));
  replies[THREAD_READ] = CRASHED;

  await buttonNamed(screen, EARLIER).trigger('click');

  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(UNREAD));
  expect(shownTexts(screen)).toEqual(textsOf(4, 23));
  replies[THREAD_READ] = OLDER;
  await buttonNamed(screen, EARLIER).trigger('click');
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
  await vi.waitFor(() => buttonNamed(screen, 'Post'));
  return { replies, sent, screen, queryClient, field: screen.get<HTMLTextAreaElement>(FIELD), press: () => buttonNamed(screen, 'Post').trigger('click') };
}

const shownLine = (screen: VueWrapper): string => screen.get(`${BLOCK} p[aria-live="polite"]`).text();

test('recordHistory__when_the_owner_is_locked_out__then_the_entries_show_and_the_field_does_not', async () => {
  const { screen, queryClient } = await opened(pageReplies(NEWEST));

  // Only once the login is read does a page with no field say anything.
  await vi.waitFor(() => expect([queryClient.getQueryState(OWNER_SESSION_KEY)?.status, shownTexts(screen)]).toEqual(['success', textsOf(4, 23)]));
  await flushPromises();

  expect(screen.find(FIELD).exists()).toBe(false);
});

test('recordHistory__when_a_comment_is_written__then_one_change_is_posted_and_the_page_shows_it_from_the_next_read', async () => {
  const posted = heldReply(WRITTEN);
  const { replies, sent, screen, field, press } = await openedUnlocked(posted.reply);
  await field.setValue('  Start with\u0001the command line half.\nThe page can wait. ');
  const nextRead = heldReply(ok(threadPage([threadEntry('e1', { text: WORDS })])));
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
});

test.each<[string, string | null, string]>([
  ['certain', null, 'Closes nothing. The turn passes to the agent.'], ['not certain', 'E-9001.md cannot be read', 'Closes nothing.'],
])('recordHistory__when_the_turn_is_%s__then_the_page_promises_only_what_a_post_does', async (_case, problem, said) => {
  const { screen, replies, queryClient } = await openedUnlocked(WRITTEN);
  Object.assign(replies, { [THREAD_READ]: ok(threadPage([threadEntry('e1')], { turn: { whose: 'owner', record: RECORD_ID, entry: null, problem } })) });
  await queryClient.invalidateQueries();

  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(['Note e1']));
  expect(buttonNamed(screen, 'Post').element.nextElementSibling?.textContent).toBe(said);
});

test('recordHistory__when_one_entry_is_earlier__then_the_button_counts_one_entry', async () => {
  const { screen } = await opened(pageReplies(ok(threadPage(notes(2, 21), { total: 21, older: 'e2' }))));

  await vi.waitFor(() => buttonNamed(screen, '1 earlier entry'));
});

test('recordHistory__when_new_words_follow_a_written_comment__then_the_page_no_longer_says_it_is_written', async () => {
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

test('recordHistory__when_words_are_sent_again__then_only_the_same_words_not_yet_written_keep_their_turn_id', async () => {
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

test('recordHistory__when_the_login_ends_on_a_comment__then_its_words_stay_and_the_page_says_how_to_go_on', async () => {
  const { replies, screen, field, press } = await openedUnlocked(refusedFor(403, 'session'));
  await field.setValue(WORDS);
  replies[SESSION_READ] = LOCKED;

  await press();

  await vi.waitFor(() => expect([shownLine(screen).includes('Unlock again'), shownLine(screen).includes('leaving this page drops these words'),
    screen.get<HTMLTextAreaElement>(FIELD).element.value, buttonNamed(screen, 'Post').attributes('disabled')]).toEqual([true, true, WORDS, '']));
});

test.each(['csrf', 'session'])('recordHistory__when_a_comment_is_refused_for_%s_and_the_login_is_live__then_its_words_stay_and_the_page_says_to_send_them', async (reason) => {
  const { screen, field, press } = await openedUnlocked(refusedFor(403, reason));
  await field.setValue(WORDS);

  await press();

  await vi.waitFor(() => expect([shownLine(screen).includes('press Post'), /Reload|Unlock/.test(shownLine(screen)), field.element.value,
    buttonNamed(screen, 'Post').attributes('disabled')]).toEqual([true, false, WORDS, undefined]));
});

test('recordHistory__when_a_comment_is_refused_for_a_gone_login_and_the_login_read_gets_no_answer__then_the_page_does_not_say_it_is_live', async () => {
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

test('recordHistory__when_words_grow_too_long_after_a_send__then_the_page_still_says_what_became_of_it', async () => {
  const { screen, field, press } = await openedUnlocked(STOPPED);
  await field.setValue(WORDS);
  await press();
  await vi.waitFor(() => expect(shownLine(screen)).toContain('may have been written'));

  await field.setValue('a'.repeat(2001));

  expect([shownLine(screen).includes('too long to send'), shownLine(screen).includes('may have been written')]).toEqual([true, true]);
});

const FOUR_BYTES = '😀';  // one character, two UTF-16 units and four bytes, the most a character takes
test.each<[number, boolean]>([[2000, false], [2001, true]])('recordHistory__when_a_comment_has_%i_characters_of_four_bytes__then_only_more_than_2000_are_held_whole', async (count, tooLong) => {
  const { sent, screen, field, press } = await openedUnlocked(WRITTEN);
  const words = FOUR_BYTES.repeat(count);

  await field.setValue(words);
  const said = shownLine(screen).includes('too long to send');
  await press();
  await flushPromises();

  expect([said, (sentTo(sent, CHANGES) as readonly OwnerComment[]).map((comment) => comment.text === words)]).toEqual(tooLong ? [true, []] : [false, [true]]);
  if (tooLong) expect(field.element.value).toBe(words);
});
