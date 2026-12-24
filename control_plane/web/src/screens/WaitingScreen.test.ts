// Waiting for you as the owner meets it: what cannot be read stands apart from what waits, and an item with typed words stays until another is opened.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { WaitingEntry, WaitingReply } from '../api/resources';
import { threadEntry, threadPage } from '../history/threadFixtures';
import OwnerReply from '../owner/OwnerReply.vue';
import { buttonNamed, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, UNLOCKED, WRITES_ON, WRITTEN_CHANGE, type ScriptedReply } from '../owner/screenRuns';
import RecordTurn from '../record/RecordTurn.vue';
import { relatedRecord } from '../record/replyFixtures';
import { entry, record } from '../waiting/waitingFixtures';
import WaitingScreen from './WaitingScreen.vue';

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.restoreAllMocks();
});

const THREAD_READ = 'GET /api/records/{record_id}/thread';
const WAITING_READ = 'GET /api/waiting';
const ASKED = { ...record('task', 'BIL-9201'), title: 'The invoice carries a number' };
const ASKS = entry('agent-question', ASKED, { bound: null, bound_section: null });
const HELD = entry('owner-question', record('question', 'Q-billing-9102'), { bound: null, bound_section: null,
  turn: { whose: 'owner', record: 'Q-billing-9102', entry: null, problem: 'unknown decision D-T-9299' } });
const MISTYPED = entry('unreadable', record('decision', 'D-T-9103'), { bound: null, bound_section: null,
  turn: { whose: 'nobody', record: 'D-T-9103', entry: null, problem: 'D-T-9103 is actve, a state this harness does not know' } });
const ROADMAP = { name: 'modules/shipping/roadmap.json', problem: 'modules/shipping/roadmap.json cannot be read' };
const TARGET = { type: 'owner-question', id: 'Q-billing-9104', bound_id: 'Q-billing-9104', bound_kind: 'question', bound_section: 'What the team would do',
  bound_text: 'Send them by email.', rec_tag: 'rec:4e9a21ef', digest_day: null, recommends: true, verdict: false };
const LISTED: WaitingReply = { items: [ASKS, HELD, MISTYPED], unread: [ROADMAP] };
const REFUSAL = 'E-9700.md has no closing frontmatter line; fix it by hand first';
const CANNOT_ANSWER = 'You cannot answer here until this is put right.';

async function opened(address: string) {
  const replies: Record<string, ScriptedReply> = {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': UNLOCKED, 'GET /api/settings': ok({ pr_url_base: null, pr_repo_name: '' }),
    [WAITING_READ]: ok(LISTED), 'GET /api/tasks/{record_id}': ok(ASKED), 'GET /api/questions/{record_id}': ok(HELD.record), 'POST /api/owner/changes': ok(WRITTEN_CHANGE),
    [THREAD_READ]: ok(threadPage([threadEntry('e1', { entry_kind: 'question', text: 'A dash, or nothing?' })])),
  };
  scriptApi(replies);
  const { global, queryClient } = await screenSetup(address, OWNER_PLACE);
  const screen = mount(WaitingScreen, { global });
  await vi.waitFor(() => expect(screen.findAll('a[id^="r-"]').length).toBeGreaterThan(0));
  return { replies, screen, queryClient };
}

test('waitingScreen__when_a_turn_cannot_be_told__then_that_record_stands_apart_and_the_heading_counts_it_apart', async () => {
  const { screen } = await opened('/waiting');

  const apart = screen.findAll('h2').find((heading) => heading.text() === 'Cannot be read');
  expect(screen.get('h1').text()).toBe('Waiting for you2 · 2 cannot be read');
  expect([...(apart?.element.parentElement?.querySelectorAll('a') ?? [])].map((row) => row.id)).toEqual(['r-D-T-9103']);
  expect([apart?.element.parentElement?.textContent?.includes(ROADMAP.problem), screen.text().split(ROADMAP.problem).length]).toEqual([true, 2]);
  expect(screen.get('#r-Q-billing-9102').text()).toContain('not certain');
});

const FIELD = 'textarea[aria-label="Your comment"]';
const FEWER = ok({ items: [HELD, MISTYPED], unread: [] } satisfies WaitingReply);

/** A question whose box for the owner's own words is open. */
async function openedToAnswer(...others: readonly WaitingEntry[]) {
  const { replies, screen } = await opened('/waiting');
  const asked = entry('owner-question', record('question', 'Q-billing-9104'));
  Object.assign(replies, { [WAITING_READ]: ok({ items: [asked, ...others], unread: [] } satisfies WaitingReply), 'GET /api/questions/{record_id}': ok(asked.record),
    'GET /api/owner/targets/{record_id}': ok(TARGET), 'POST /api/owner/previews': refusedFor(409, 'cli', REFUSAL) });
  await screen.vm.$router.push('/waiting?order=oldest');
  await vi.waitFor(() => buttonNamed(screen, 'Answer in my own words'));
  await buttonNamed(screen, 'Answer in my own words').trigger('click');
  return { asked, replies, screen };
}

/** The first item with words typed under it, opened by no address, as the screen falls back to it. */
async function typedInTheFirst() {
  const { replies, screen, queryClient } = await opened('/waiting');
  await vi.waitFor(() => screen.get(FIELD));
  await screen.get(FIELD).setValue('A dash.');
  return { replies, screen, queryClient };
}

const openedWords = (screen: VueWrapper): readonly string[] => [screen.get('article h1').text(), screen.get<HTMLTextAreaElement>(FIELD).element.value];

test.each([
  ['its own row is pressed', `/waiting?open=${ASKED.id}`],
  ['a chip leaves it out', '/waiting?type=owner-question'],
])('waitingScreen__when_words_are_typed_in_an_item_and_%s__then_it_stays_open_with_them_through_a_refused_post', async (_case, address) => {
  const { replies, screen } = await typedInTheFirst();
  Object.assign(replies, { [WAITING_READ]: FEWER, 'POST /api/owner/changes': refusedFor(409, 'cli', REFUSAL) });

  await screen.vm.$router.push(address);
  await flushPromises();
  await buttonNamed(screen, 'Post').trigger('click');

  await vi.waitFor(() => expect([screen.findAll('a[id^="r-"]').length, screen.text().includes(REFUSAL)]).toEqual([2, true]));
  expect(openedWords(screen)).toEqual([ASKED.title, 'A dash.']);
});

test.each([
  ['an answer is typed too', 'Only on Mondays.', '', 'Q-billing-9104'],
  ['a second comment is typed', '', 'And the shop.', 'Q-billing-9104'],
  ['nothing else is typed', '', '', HELD.record.id],
])('waitingScreen__when_a_comment_is_written_and_%s__then_a_chip_opens_the_first_row_only_over_no_words', async (_case, answer, comment, openedId) => {
  const { screen, replies } = await openedToAnswer();
  await screen.get('textarea[name="words"]').setValue(answer);
  await screen.get(FIELD).setValue('Ask the desk.');
  replies[WAITING_READ] = FEWER;
  await buttonNamed(screen, 'Post').trigger('click');
  await vi.waitFor(() => expect(screen.text()).toContain('Your comment is written.'));
  await screen.get(FIELD).setValue(comment);

  await screen.vm.$router.push('/waiting?order=newest');
  await flushPromises();

  const typed = screen.findAll<HTMLTextAreaElement>('textarea').map((box) => box.element.value).filter((words) => words !== '');
  expect([screen.get('section').attributes('aria-label'), typed]).toEqual([openedId, [answer, comment].filter((words) => words !== '')]);
});

test('waitingScreen__when_typed_words_are_erased__then_a_chip_opens_the_first_row_again', async () => {
  const { replies, screen } = await typedInTheFirst();
  await screen.get(FIELD).setValue('');
  replies[WAITING_READ] = FEWER;

  await screen.vm.$router.push('/waiting?type=owner-question');
  await flushPromises();

  expect(screen.get('section').attributes('aria-label')).toBe(HELD.record.id);
});

test('waitingScreen__when_a_comment_empties_the_chosen_module__then_the_filter_falls_away_and_the_page_still_says_it_is_written', async () => {
  const { replies, screen, queryClient } = await opened('/waiting');
  const shipped = entry('agent-question', { ...ASKED, module: 'shipping' }, { bound: null, bound_section: null });
  replies[WAITING_READ] = ok({ items: [shipped, HELD], unread: [] } satisfies WaitingReply);
  await queryClient.invalidateQueries();
  await screen.vm.$router.push('/waiting?module=shipping');
  await screen.get(FIELD).setValue('A dash.');
  replies[WAITING_READ] = FEWER;

  await buttonNamed(screen, 'Post').trigger('click');

  await vi.waitFor(() => expect(screen.vm.$route.fullPath).toBe('/waiting'));
  await flushPromises();
  expect([screen.get('article h1').text(), screen.text().includes('Your comment is written.')]).toEqual([ASKED.title, true]);
});

test('waitingScreen__when_the_list_is_asked_for_over_typed_words__then_a_narrow_window_shows_it_and_the_item_s_address_brings_the_words_back', async () => {
  const { replies, screen, queryClient } = await typedInTheFirst();
  const listIsHidden = (): boolean => screen.get('h1').element.parentElement!.classList.contains('max-wide:hidden');
  const itemsRow = `/waiting?open=${ASKED.id}`;
  const seen: boolean[] = [];

  for (const address of [itemsRow, '/waiting', itemsRow]) {
    await screen.vm.$router.push(address);
    await flushPromises();
    seen.push(listIsHidden());
    replies[WAITING_READ] = FEWER;  // the list drops the item meanwhile
    await queryClient.invalidateQueries();
  }

  expect([seen, openedWords(screen)]).toEqual([[true, false, true], [ASKED.title, 'A dash.']]);
});

test('waitingScreen__when_the_list_is_refused__then_the_heading_gives_no_number_until_a_list_is_read', async () => {
  const refused: ScriptedReply = { status: 503, body: { type: 'about:blank', title: 'Service Unavailable', status: 503, detail: 'the folder escalations cannot be read' } };
  const { replies, screen, queryClient } = await opened('/waiting');
  const headings: string[] = [];

  for (const reply of [refused, ok({ items: [], unread: [] } satisfies WaitingReply)]) {
    replies[WAITING_READ] = reply;
    await queryClient.invalidateQueries();
    await flushPromises();
    headings.push(screen.get('h1').text());
  }

  expect(headings).toEqual(['Waiting for you', 'Waiting for you0']);
});

test('waitingScreen__when_a_listed_question_waits_because_of_its_escalation__then_the_item_shows_the_list_s_turn_and_not_the_question_s_own', async () => {
  const { replies, screen } = await opened('/waiting');
  const escalation = record('escalation', 'E-9001');
  const question = { ...record('question', 'Q-billing-9101'), related: [{ ...relatedRecord('escalations', 'E-9001', null), kind: 'escalation' as const }] };
  const listed = entry('escalation', question, { escalation, bound: { id: 'E-9001', kind: 'escalation' }, turn: { whose: 'owner', record: 'E-9001', entry: null, problem: null } });
  Object.assign(replies, { [WAITING_READ]: ok({ items: [listed], unread: [] } satisfies WaitingReply),
    [THREAD_READ]: ok(threadPage([threadEntry('e9')], { turn: { whose: 'nobody', record: question.id, entry: null, problem: null } })) });

  await screen.vm.$router.push('/waiting?order=oldest');

  await vi.waitFor(() => expect(screen.text()).toContain('Note e9'));
  expect(screen.getComponent(RecordTurn).text()).toBe('waits for youbecause of E-9001');
});

async function refusedThenUncertain(...others: readonly WaitingEntry[]) {
  const { asked, replies, screen } = await openedToAnswer(...others);
  await screen.get('textarea[name="words"]').setValue('Only on Mondays.');
  const uncertain = { ...asked, bound: null, bound_section: null, turn: { ...asked.turn, problem: 'E-9700.md has no closing frontmatter line' } };
  replies[WAITING_READ] = ok({ items: [uncertain, ...others], unread: [] } satisfies WaitingReply);
  await buttonNamed(screen, 'Answer and close').trigger('click');
  await vi.waitFor(() => expect(screen.getComponent(RecordTurn).text()).toContain('Not certain whose turn it is'));
  return screen;
}

test('waitingScreen__when_a_problem_arrives_after_a_refused_answer__then_the_owner_s_words_and_the_reason_stay', async () => {
  const screen = await refusedThenUncertain();

  expect([screen.get<HTMLTextAreaElement>('textarea[name="words"]').element.value, screen.text().includes(REFUSAL)]).toEqual(['Only on Mondays.', true]);
});

test('waitingScreen__when_another_item_with_a_problem_is_opened_after_a_refused_answer__then_no_reply_form_is_kept_for_it', async () => {
  const screen = await refusedThenUncertain(HELD);

  await screen.vm.$router.push(`/waiting?open=${HELD.record.id}`);

  await vi.waitFor(() => expect(screen.get('article h1').text()).toBe(HELD.record.title ?? HELD.record.id));
  expect([screen.findComponent(OwnerReply).exists(), screen.text().includes(CANNOT_ANSWER)]).toEqual([false, true]);
});

test.each([
  ['a problem', HELD, true],
  ['no problem', ASKS, false],
])('waitingScreen__when_an_item_that_binds_no_reply_has_%s__then_it_says_the_owner_cannot_answer_only_for_a_problem', async (_case, item, said) => {
  const { screen } = await opened(`/waiting?open=${item.record.id}`);
  await vi.waitFor(() => screen.get(FIELD));

  await screen.get(FIELD).setValue('Ask the desk.');  // words in the history bring no reply form
  await flushPromises();

  expect([screen.text().includes(CANNOT_ANSWER), screen.findComponent(OwnerReply).exists()]).toEqual([said, false]);
});
