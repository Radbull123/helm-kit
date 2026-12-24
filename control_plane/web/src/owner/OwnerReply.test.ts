import { enableAutoUnmount, flushPromises, mount, type GlobalMountOptions, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { computed } from 'vue';
import type { Router } from 'vue-router';
import type { CliResult, PreviewReply, ReplyTargetReply } from '../api/owner';
import { problemSentence } from '../api/problems';
import type { OwnerDecidesReply, RecordReply, WaitingEntry } from '../api/resources';
import Pill from '../components/Pill.vue';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import { threadPage } from '../history/threadFixtures';
import { RECORD_COLLECTIONS, WAITING_PATH } from '../paths';
import { relatedRecord, reply } from '../record/replyFixtures';
import RecordScreen from '../screens/RecordScreen.vue';
import WaitingScreen from '../screens/WaitingScreen.vue';
import { entry, record } from '../waiting/waitingFixtures';
import type { PagePlace } from './ownerOrigin';
import OwnerReply from './OwnerReply.vue';
import {
  buttonNamed, CSRF, heldInTheBrowser, heldReply, LOCKED, LOOPBACK_PLACE, NO_ANSWER, NOT_FOUND, ok, OWNER_PLACE, press, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED,
  WRITES_OFF, WRITES_ON, type ScriptedReply,
} from './screenRuns';

const AGREE = 'Agree with the team';
const OWN_WORDS = 'Answer in my own words';
const PICK_BLOCK = 'section[aria-label="What you decide · team\'s pick"]';
const DECISION_ID = 'D-T-9102';
const RECORD_PATH = `/decisions/${DECISION_ID}`;
const SHOWN_TAG = 'rec:dd0a9124';
const WORDS = 'Archive them after two years.';
const CYRILLIC_WORDS = 'а'.repeat(1400);  // well inside 2000 characters, and 8,400 bytes once urlencoded (%D0%B0 each)
// The CLI's own words for changed words; the page goes by the refusal's kind, which test_owner_answer.py holds the real CLI to.
const CHANGED = 'D-T-9102 changed after the page showed it, so what would be written is not what you saw; preview it again';
const CHANGED_SAID = 'The text you reply to, or what your reply would record, changed after you saw it, so nothing was written. '
  + 'Send it again: you see both as they are now before anything is written.';
const TEXT_CHANGED = refusedFor(409, 'cli', CHANGED, 'stale');
const NEW_TEXT = 'Archive after two years.';
const STATEMENT = 'Archive paid invoices after a year.';
const CONFIRM = `1796374800.${'a'.repeat(64)}.${'b'.repeat(64)}`;
const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const TARGET_READ = 'GET /api/owner/targets/{record_id}';
const PREVIEWS = 'POST /api/owner/previews';
const WRITES = 'POST /api/owner/writes';
const TARGET = ok({
  type: 'decision', id: DECISION_ID, bound_id: DECISION_ID, bound_kind: 'decision', bound_section: 'Decision',
  bound_text: 'Archive after a year.', rec_tag: SHOWN_TAG, digest_day: '2026-11-05', recommends: true, verdict: true,
} satisfies ReplyTargetReply);
const FORM_PROPS = { id: DECISION_ID, decidable: true };

function cliResult(fields: Partial<CliResult>): CliResult {
  return { status: 'written', records: [], commits: [], released: [], answered: [], echo: '', reason: '', rec_tag: SHOWN_TAG,
    current_rec_tag: '', current_status: '', refusal: '', preview: null, ...fields };
}

const PREVIEWED = ok({ result: cliResult({ status: 'preview', preview: { statement: STATEMENT, answer: '', bottom_line: '', files: [`decisions/${DECISION_ID}.md`],
  source: `the owner via control plane; ${SHOWN_TAG}` } }), confirm: CONFIRM } satisfies PreviewReply);
const WRITTEN = ok(cliResult({ commits: ['c0ffee1'], records: [{ step: 'verdict', id: DECISION_ID, commit: 'c0ffee1' }],
  echo: `Recorded via control plane: ${DECISION_ID} = 'ok'` }));

const DECISION_READ = 'GET /api/decisions/{record_id}';
const QUESTION_READ = 'GET /api/questions/{record_id}';
const TASK_READ = 'GET /api/tasks/{record_id}';
const WAITING_READ = 'GET /api/waiting';
const SETTINGS_READ = 'GET /api/settings';
const DECIDES_READ = 'GET /api/waiting/decides/{record_id}';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const NO_THREAD = ok(threadPage());
const OWNER_DECIDES = ok({ decides: true } satisfies OwnerDecidesReply);
const NOTHING_TO_DECIDE = ok({ decides: false } satisfies OwnerDecidesReply);
const NARROW_HIDDEN = 'max-wide:hidden';
const SETTINGS = ok({ pr_url_base: null, pr_repo_name: '' });
const DECISION = reply('decision', {}, { id: DECISION_ID, status: 'pending-review' });
const ANSWERED_DECISION = reply('decision', {}, { id: DECISION_ID, status: 'active' });
const PAGE_TEXT = 'Archive them some day.';  // what the page read before the text the server binds to was written
const OLDER_DECISION = { ...DECISION, sections: [{ name: 'Decision', text: PAGE_TEXT }] };
const LISTED = entry('decision', DECISION, { verdict: true, bound_section: 'Decision' });
const QUESTION_ID = 'Q-billing-9101';
const OTHER_QUESTION_ID = 'Q-billing-9106';
const ANSWERED_QUESTION = reply('question', {}, { id: QUESTION_ID, status: 'answered' });
const QUESTION_ENTRY = entry('owner-question',
  record('question', QUESTION_ID, 'billing', null, { Question: 'May we?', 'What the team would do': 'Send them by email.' }));
const OTHER_ENTRY = entry('owner-question',
  record('question', OTHER_QUESTION_ID, 'billing', null, { Question: 'Who signs?', 'What the team would do': 'Sign them by hand.' }));

function questionTarget(id: string, boundText: string, recTag: string): ScriptedReply {
  return ok({
    type: 'owner-question', id, bound_id: id, bound_kind: 'question', bound_section: 'What the team would do', bound_text: boundText,
    rec_tag: recTag, digest_day: null, recommends: true, verdict: false,
  } satisfies ReplyTargetReply);
}

const QUESTION_TARGET = questionTarget(QUESTION_ID, 'Send them by email.', 'rec:4e9a21ef');
const OTHER_QUESTION_TARGET = questionTarget(OTHER_QUESTION_ID, 'Sign them by hand.', 'rec:5c7d9e1f');
const WAITING_ITEMS: readonly WaitingEntry[] = [QUESTION_ENTRY, OTHER_ENTRY, LISTED];
const AFTER_WRITE_ITEMS: readonly WaitingEntry[] = [OTHER_ENTRY];  // what waits once the reply is written
const OTHER_MODULE_ID = 'Q-payroll-9107';
const NO_BILLING_LEFT: readonly WaitingEntry[] = [entry('owner-question',
  record('question', OTHER_MODULE_ID, 'payroll', null, { Question: 'Which bank?', 'What the team would do': 'Pay through the old one.' }))];
const OTHER_DECISION_ID = 'D-T-9103';
const OTHER_DECISION = reply('decision', {}, { id: OTHER_DECISION_ID, status: 'pending-review' });
const OTHER_DECISION_TARGET = ok({
  type: 'decision', id: OTHER_DECISION_ID, bound_id: OTHER_DECISION_ID, bound_kind: 'decision', bound_section: 'Decision',
  bound_text: 'Send reminders weekly.', rec_tag: 'rec:98fc9c07', digest_day: '2026-11-05', recommends: true, verdict: true,
} satisfies ReplyTargetReply);
const TASK_ID = 'BIL-9001';
const TASK = reply('task', {}, { id: TASK_ID, title: 'Send the invoice' });
const SERVER_DOWN_WORDS = 'server is not answering';

function replies(previewAnswer: ScriptedReply, writeAnswer: ScriptedReply): Record<string, ScriptedReply> {
  return {
    [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [TARGET_READ]: TARGET, [PREVIEWS]: previewAnswer, [WRITES]: writeAnswer,
    [DECISION_READ]: ok(DECISION), [WAITING_READ]: ok({ items: WAITING_ITEMS }), [SETTINGS_READ]: SETTINGS,
    [DECIDES_READ]: OWNER_DECIDES, [THREAD_READ]: NO_THREAD,
  };
}

// The login ends as this route's refusal is answered, so the one session read after it is the one the refusal asked for.
function endLoginOn(scripted: Record<string, ScriptedReply>, route: string): void {
  Object.defineProperty(scripted, route, {
    get: () => {
      scripted[SESSION_READ] = LOCKED;
      return refusedFor(403, 'session');
    },
  });
}

async function confirmThrough(page: VueWrapper, approve: string): Promise<void> {
  await vi.waitFor(() => buttonNamed(page, approve));
  await buttonNamed(page, approve).trigger('click');
  await vi.waitFor(() => buttonNamed(page, 'Record it'));
}

/** A page the form is mounted in: where it opens, the target the server reads for its record, and the choice that approves it. */
interface Door {
  readonly path: string;
  readonly open: (global: GlobalMountOptions) => VueWrapper;
  readonly target: ScriptedReply;
  readonly approve: string;
}

const RECORD_DOOR: Door = {
  path: RECORD_PATH, open: (global) => mount(RecordScreen, { props: { collection: 'decisions', id: DECISION_ID }, global }),
  target: TARGET, approve: AGREE,
};
/** The Waiting pane that holds one item. */
const paneOf = (recordId: string): string => `section[aria-label="${recordId}"]`;
const QUESTION_PANE = paneOf(QUESTION_ID);
const OPENED_ITEM_DOOR: Door = {
  path: `${WAITING_PATH}?open=${QUESTION_ID}`, open: (global) => mount(WaitingScreen, { global }), target: QUESTION_TARGET, approve: AGREE,
};
const FIRST_ITEM_DOOR: Door = { ...OPENED_ITEM_DOOR, path: WAITING_PATH };
const MODULE_ITEM_DOOR: Door = { ...OPENED_ITEM_DOOR, path: `${WAITING_PATH}?module=billing&open=${QUESTION_ID}` };

function headings(page: Pick<VueWrapper, 'findAll'>): readonly string[] {
  return page.findAll('h2').map((heading) => heading.text());
}

async function writeThrough(page: VueWrapper, approve: string): Promise<void> {
  await confirmThrough(page, approve);
  await buttonNamed(page, 'Record it').trigger('click');
  await vi.waitFor(() => expect(headings(page)).toContain('Recorded'));
}

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.restoreAllMocks();
});

test.each<[string, string, ScriptedReply, string]>([
  ['a refusal of harness owner', WORDS, TEXT_CHANGED, CHANGED_SAID],
  ['words past the size an owner body may have', CYRILLIC_WORDS, refusedFor(413, 'too large'), 'Shorten your words'],
])('ownerReply__when_the_preview_is_refused_for_%s__then_the_compose_step_says_why', async (_case, typed, answer, says) => {
  const sent = scriptApi(replies(answer, WRITTEN));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await (await vi.waitFor(() => buttonNamed(form, OWN_WORDS))).trigger('click');

  await form.get('textarea').setValue(typed);
  await buttonNamed(form, 'Reject with these words').trigger('click');

  await vi.waitFor(() => expect(form.find('[role="alert"]').exists()).toBe(true));
  expect([form.get('[role="alert"]').text(), form.get('textarea').element.value, sentTo(sent, PREVIEWS)]).toEqual([
    expect.stringContaining(says), typed,
    [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'no', rec_tag: SHOWN_TAG, words: typed, csrf: CSRF }],
  ]);
});

test.each<[string, string, (form: VueWrapper) => Promise<void>]>([
  ['its preview', PREVIEWS, async (form) => {
    await (await vi.waitFor(() => buttonNamed(form, AGREE))).trigger('click');
  }],
  ['its target read', TARGET_READ, async () => undefined],
])('ownerReply__when_%s_is_refused_because_the_login_ended__then_the_form_reads_the_login_again_and_says_it_is_locked', async (_case, refusedRoute, act) => {
  const scripted = replies(PREVIEWED, WRITTEN);
  endLoginOn(scripted, refusedRoute);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });

  await act(form);

  await vi.waitFor(() => expect(form.text()).toContain('Locked.'));
  expect(sentTo(sent, SESSION_READ)).toHaveLength(2);
});

test('ownerReply__when_the_write_is_refused_because_the_login_ended__then_the_form_reads_the_login_again', async () => {
  const scripted = replies(PREVIEWED, WRITTEN);
  endLoginOn(scripted, WRITES);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await confirmThrough(form, AGREE);

  await buttonNamed(form, 'Record it').trigger('click');

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ)).toHaveLength(2));
});

/** The form's text with every Details left out: what the owner sees before he opens one. */
function inSight(form: VueWrapper): string {
  return form.findAll('details:not([open])').reduce((text, details) => text.replace(details.text(), ''), form.text());
}

const CODES = ['rec:', 'the owner via control plane', '.md', 'c0ffee1'];

// The sentence of each outcome is replyOutcome's own table; here, one case per way the form goes on. role: how the sentence is announced.
test.each<[string, ScriptedReply, string, string, string, string, readonly string[], readonly string[]]>([
  ['refused', TEXT_CHANGED, CHANGED_SAID, 'Not written', 'alert', SHOWN_TAG, ['Preview again'], []],
  ['written', WRITTEN, 'the decision is now in force', 'Recorded', 'status', `verdict ${DECISION_ID} c0ffee1`, [], [RECORD_PATH]],
  ['stopped after its claim', ok(cliResult({ status: 'stopped', records: [{ step: 'claim', id: QUESTION_ID, commit: 'c0ffee1' }], reason: 'the second commit failed' })),
    'is not recorded', 'Not finished', 'alert', 'the second commit failed', ['Preview again'], []],
  ['given no answer', NO_ANSWER, 'nothing is known', 'Outcome unknown', 'alert', SHOWN_TAG, [], []],
])('ownerReply__when_the_write_is_%s__then_the_form_says_so_in_plain_words_and_keeps_the_codes_in_a_closed_details', async (_case, answer, says, landsOn, role, inDetails, buttons, links) => {
  const sent = scriptApi(replies(PREVIEWED, answer));
  const { router, global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { ...FORM_PROPS, nextLink: false }, global, attachTo: document.body });
  await confirmThrough(form, AGREE);
  const confirmStep = inSight(form);
  const recordIt = buttonNamed(form, 'Record it');
  const focused = vi.spyOn(HTMLHeadingElement.prototype, 'focus');

  await Promise.all([recordIt.trigger('click'), recordIt.trigger('click')]);  // a double click: both land before any answer

  await vi.waitFor(() => expect(form.get('h2').text()).toBe(landsOn));
  const outcome = inSight(form);
  expect([confirmStep.includes('Archive after a year.'), confirmStep.includes('Yes, as it stands'), outcome.includes(says)]).toEqual([true, true, true]);
  expect(CODES.filter((code) => confirmStep.includes(code) || outcome.includes(code))).toEqual([]);
  expect(form.get(`p[role="${role}"]`).text()).toContain(says);
  expect(form.get('details').text()).toContain(inDetails);
  expect(form.get('details').text()).not.toContain(CHANGED);  // a refusal's reason is the page's sentence, not repeated in the CLI's words
  expect(document.activeElement).toBe(form.get('h2').element);
  expect(focused.mock.calls).toEqual([[{ preventScroll: true }]]);  // the page does not jump under an owner who reads on
  expect([form.findAll('button').map((button) => button.text()), form.findAll('a').map((link) => link.attributes('href')), outcome.includes('Waiting for you')])
    .toEqual([buttons, links, false]);
  expect([sentTo(sent, WRITES), heldInTheBrowser(CONFIRM, router)])
    .toEqual([[{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'ok', rec_tag: SHOWN_TAG, csrf: CSRF, confirm: CONFIRM }], false]);
});

const ESCALATION_ID = 'E-9001';
const ESCALATION_TARGET = ok({ type: 'escalation', id: QUESTION_ID, bound_id: ESCALATION_ID, bound_kind: 'escalation', bound_section: 'Recommendation',
  bound_text: 'Use the reserve.', rec_tag: 'rec:5c7d9e1f', digest_day: null, recommends: true, verdict: false } satisfies ReplyTargetReply);
const STOPPED_AFTER_ITS_DECISION = ok(cliResult({ status: 'stopped', records: [{ step: 'decide', id: DECISION_ID, commit: 'c0ffee1' }], reason: 'the answer commit failed' }));

// A saved decision closed the escalation, so the escalation's page has no form left: only the question's own page can finish the answer.
test.each<[string, string, ScriptedReply, ScriptedReply, string, readonly string[], readonly string[]]>([
  ["stops after its decision on the question's own page", QUESTION_ID, QUESTION_TARGET, STOPPED_AFTER_ITS_DECISION, 'Not finished', ['Preview again'], [RECORD_PATH]],
  ["stops after its decision on its escalation's page", ESCALATION_ID, ESCALATION_TARGET, STOPPED_AFTER_ITS_DECISION, 'Not finished', [], [RECORD_PATH, `/questions/${QUESTION_ID}`]],
  ["is refused on its escalation's page", ESCALATION_ID, ESCALATION_TARGET, TEXT_CHANGED, 'Not written', ['Preview again'], []],
  ["is written on its escalation's page", ESCALATION_ID, ESCALATION_TARGET, WRITTEN, 'Recorded', [], [RECORD_PATH]],
])('ownerReply__when_an_answer_%s__then_the_form_offers_the_way_that_finishes_it_if_one_is_left', async (_case, id, target, answer, landsOn, buttons, links) => {
  scriptApi({ ...replies(PREVIEWED, answer), [TARGET_READ]: target });
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { id, decidable: true, nextLink: false }, global });
  await confirmThrough(form, AGREE);

  await buttonNamed(form, 'Record it').trigger('click');

  await vi.waitFor(() => expect(headings(form)).toContain(landsOn));
  expect([form.findAll('button').map((button) => button.text()), form.findAll('a').map((link) => link.attributes('href'))]).toEqual([buttons, links]);
});

test.each<[string, Door, Readonly<Record<string, ScriptedReply>>, (page: VueWrapper, router: Router) => Promise<unknown>, string]>([
  ['a record page is given another record', RECORD_DOOR, { [DECISION_READ]: ok(OTHER_DECISION), [TARGET_READ]: OTHER_DECISION_TARGET },
    (page) => page.setProps({ collection: 'decisions', id: OTHER_DECISION_ID }), 'Send reminders weekly.'],
  ['the Waiting screen opens the next item', OPENED_ITEM_DOOR, { [TARGET_READ]: OTHER_QUESTION_TARGET },
    (_page, router) => router.push(`${WAITING_PATH}?open=${OTHER_QUESTION_ID}`), 'Sign them by hand.'],
])('ownerReply__when_%s_during_a_confirm__then_the_confirm_and_its_token_are_dropped', async (_case, door, nextReplies, moveOn, nextText) => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: door.target };
  const sent = scriptApi(scripted);
  const { router, global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await confirmThrough(page, door.approve);
  Object.assign(scripted, nextReplies);

  await moveOn(page, router);

  await vi.waitFor(() => expect(page.text()).toContain(nextText));
  await vi.waitFor(() => buttonNamed(page, AGREE));  // the next record's own compose step
  expect([page.findAll('button').some((button) => button.text() === 'Record it'), sentTo(sent, WRITES)]).toEqual([false, []]);
});

test('ownerReply__when_a_record_page_is_given_another_record_whose_read_has_not_landed__then_no_write_it_is_left_from_the_first_confirm', async () => {
  const scripted = replies(PREVIEWED, WRITTEN);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);
  await confirmThrough(page, RECORD_DOOR.approve);
  scripted[DECISION_READ] = heldReply(ok(OTHER_DECISION)).reply;  // never let go: the next record is still loading

  await page.setProps({ collection: 'decisions', id: OTHER_DECISION_ID });
  await flushPromises();

  expect([page.text().includes(DECISION_ID), page.findAll('button').map((button) => button.text()), sentTo(sent, WRITES)]).toEqual([true, [], []]);
});

// pane: the Waiting pane that holds the outcome, which a narrow window must keep showing instead of the list; a record page has none.
// left: what waits after the write. With no billing item left, the screen drops the module filter from the address itself.
// address: where the page stands once the next reads have landed. status: the record's own, as memory holds it after the write.
test.each<[string, Door, string | null, readonly WaitingEntry[], string, string]>([
  ['a record page', RECORD_DOOR, null, AFTER_WRITE_ITEMS, RECORD_PATH, 'active'],
  ['the first Waiting item, which no address names', FIRST_ITEM_DOOR, QUESTION_PANE, AFTER_WRITE_ITEMS, WAITING_PATH, 'answered'],
  ['the module filter\'s last Waiting item', MODULE_ITEM_DOOR, QUESTION_PANE, NO_BILLING_LEFT, `${WAITING_PATH}?open=${QUESTION_ID}`, 'answered'],
])('ownerReply__when_a_reply_was_written_from_%s__then_its_outcome_stays_and_the_record_shows_as_memory_now_holds_it', async (_case, door, pane, left, address, status) => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: door.target };
  scriptApi(scripted);
  const { router, global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await confirmThrough(page, door.approve);
  // The next reads: the server finds nothing left to decide, the decision is answered and the written item waits no more.
  Object.assign(scripted, { [TARGET_READ]: NOT_FOUND, [DECISION_READ]: ok(ANSWERED_DECISION), [QUESTION_READ]: ok(ANSWERED_QUESTION),
    [WAITING_READ]: ok({ items: left }) });

  await press(page, 'Record it');

  await vi.waitFor(() => expect(page.findAllComponents(Pill).map((pill) => pill.text())).toContain(status));
  expect([headings(page), page.find(paneOf(OTHER_MODULE_ID)).exists(), router.currentRoute.value.fullPath])
    .toEqual([expect.arrayContaining(['Recorded']), false, address]);
  if (pane !== null) expect(page.get(pane).classes(NARROW_HIDDEN)).toBe(false);
});

test.each<[string, Door, PagePlace, ScriptedReply, ScriptedReply, string, readonly string[], Readonly<Record<string, ScriptedReply>>?]>([
  ['owner writes are off', RECORD_DOOR, OWNER_PLACE, WRITES_OFF, UNLOCKED, '~/project/.env', []],
  ['an opened Waiting item is off the owner host', OPENED_ITEM_DOOR, LOOPBACK_PLACE, WRITES_ON, UNLOCKED, 'Open this reply there:',
    [`http://helm-cp.localhost:18800${WAITING_PATH}?open=${QUESTION_ID}`]],
  ['no login is active on a record Waiting for you does not list', RECORD_DOOR, OWNER_PLACE, WRITES_ON, LOCKED, 'Locked.', ['/unlock'],
    { [WAITING_READ]: ok({ items: [] }) }],
  ['the owner access read gets no answer', RECORD_DOOR, OWNER_PLACE, NO_ANSWER, UNLOCKED, SERVER_DOWN_WORDS, []],
])('ownerReply__when_%s__then_a_page_the_owner_decides_on_says_why_in_one_line_and_offers_nothing', async (_case, door, place, access, session, says, links, reads = {}) => {
  const sent = scriptApi({ ...replies(PREVIEWED, WRITTEN), [ACCESS_READ]: access, [SESSION_READ]: session, [TARGET_READ]: door.target, ...reads });
  const { global } = await screenSetup(door.path, place);
  const page = door.open(global);

  await vi.waitFor(() => expect(page.text()).toContain(says));

  const shownLinks = page.findAll('a').map((link) => link.attributes('href'));
  expect([shownLinks, page.findAll('button').length, sentTo(sent, TARGET_READ)]).toEqual([expect.arrayContaining([...links]), 0, []]);
});

test.each<[string, ScriptedReply, number]>([
  ['locked', LOCKED, 0],
  ['unlocked, and the server finds nothing to decide', UNLOCKED, 1],
])('ownerReply__when_a_record_has_nothing_to_decide_and_the_owner_is_%s__then_its_page_shows_no_reply_part', async (_case, session, targetReads) => {
  const sent = scriptApi({ ...replies(PREVIEWED, WRITTEN), [SESSION_READ]: session, [TARGET_READ]: NOT_FOUND, [TASK_READ]: ok(TASK),
    [DECIDES_READ]: NOTHING_TO_DECIDE });
  const { global } = await screenSetup(`/tasks/${TASK_ID}`, OWNER_PLACE);
  const page = mount(RecordScreen, { props: { collection: 'tasks', id: TASK_ID }, global });
  await vi.waitFor(() => expect([page.text().includes(TASK_ID), sentTo(sent, SESSION_READ).length]).toEqual([true, 1]));
  await vi.waitFor(() => expect(sentTo(sent, TARGET_READ)).toHaveLength(targetReads));

  await flushPromises();

  const part = page.findComponent(OwnerReply);
  expect([part.text(), headings(part), part.findAll('button').length]).toEqual(['', [], 0]);
});

test('ownerReply__when_a_locked_record_page_is_given_a_record_whose_decides_read_has_not_landed__then_it_does_not_say_what_the_first_record_decided', async () => {
  const scripted: Record<string, ScriptedReply> = { ...replies(PREVIEWED, WRITTEN), [SESSION_READ]: LOCKED, [TARGET_READ]: NOT_FOUND,
    [TASK_READ]: ok(TASK) };
  scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);
  await vi.waitFor(() => expect(page.text()).toContain('Locked.'));  // the decision is one the owner decides on
  scripted[DECIDES_READ] = heldReply(NOTHING_TO_DECIDE).reply;  // never let go: the task's own answer is still on its way

  await page.setProps({ collection: 'tasks', id: TASK_ID });
  await vi.waitFor(() => expect(page.text()).toContain(TASK_ID));
  await flushPromises();

  expect(page.text()).not.toContain('Locked.');
});

// Writes off is the edge of "access not unlocked" a cached session hides; a lock reaches its line through a refused read, tested above.
// decided: what the block shows then, the page's own text once no tag binds the other.
test.each<[string, readonly ScriptedReply[], string, readonly string[], string]>([
  ['stays ended', [WRITES_OFF], '~/project/.env', [], PAGE_TEXT],
  ['comes back', [WRITES_OFF, WRITES_ON], 'Your verdict', [AGREE, OWN_WORDS], 'Archive after a year.'],  // the compose step, not the old confirm
])('ownerReply__when_owner_access_ends_during_a_confirm_and_%s__then_no_write_it_is_left_from_that_confirm', async (_case, accessReads, says, buttonsLeft, decided) => {
  const scripted: Record<string, ScriptedReply> = { ...replies(PREVIEWED, WRITTEN), [DECISION_READ]: ok(OLDER_DECISION) };
  const sent = scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);
  await confirmThrough(page, RECORD_DOOR.approve);

  for (const access of accessReads) {
    scripted[ACCESS_READ] = access;
    await queryClient.invalidateQueries();
    await flushPromises();
  }

  await vi.waitFor(() => expect(page.text()).toContain(says));
  expect([page.findComponent(OwnerReply).findAll('button').map((button) => button.text()), sentTo(sent, WRITES), page.get(PICK_BLOCK).text()])
    .toEqual([buttonsLeft, [], `What you decide · team's pick${decided}`]);
});

test('ownerReply__when_owner_access_ends_while_a_preview_is_in_flight_and_comes_back__then_no_write_it_is_left_from_that_preview', async () => {
  const preview = heldReply(PREVIEWED);
  const scripted = replies(preview.reply, WRITTEN);
  const sent = scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);
  await (await vi.waitFor(() => buttonNamed(page, RECORD_DOOR.approve))).trigger('click');
  scripted[ACCESS_READ] = WRITES_OFF;
  await queryClient.invalidateQueries();
  await flushPromises();

  preview.release();
  await flushPromises();
  scripted[ACCESS_READ] = WRITES_ON;
  await queryClient.invalidateQueries();
  await flushPromises();

  await vi.waitFor(() => expect(page.text()).toContain('Your verdict'));
  expect([page.findComponent(OwnerReply).findAll('button').map((button) => button.text()), sentTo(sent, PREVIEWS).length, sentTo(sent, WRITES)])
    .toEqual([[AGREE, OWN_WORDS], 1, []]);
});

// The frame says the same sentence when its own reads find the server down, so the form leaves it out then.
test.each<[string, string | undefined, boolean]>([
  ['the frame is silent', undefined, true],
  ['the frame says it already', problemSentence({ kind: 'server-down' }), false],
])('ownerReply__when_a_re_read_finds_the_server_down_and_%s_during_a_confirm__then_the_confirm_stays_and_says_so_only_where_the_frame_does_not', async (_case, frameSays, formSays) => {
  const scripted = replies(PREVIEWED, WRITTEN);
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const framed = { ...global, provide: { ...global.provide, [FRAME_PROBLEM_SENTENCE as symbol]: computed(() => frameSays) } };
  const form = mount(OwnerReply, { props: FORM_PROPS, global: framed });
  await confirmThrough(form, AGREE);
  scripted[TARGET_READ] = NO_ANSWER;

  await queryClient.invalidateQueries();
  await flushPromises();

  expect([form.findAll('button').map((button) => button.text()), form.text().includes(SERVER_DOWN_WORDS)]).toEqual([['Record it', 'Back'], formSays]);
});

// A Waiting pane has its own Next, which keeps the filters and the kept item; a bare Waiting address would drop both.
test.each<[string, Door, ScriptedReply, string, string, readonly string[]]>([
  ['written from a record page', RECORD_DOOR, WRITTEN, 'Recorded', 'Next item', [WAITING_PATH]],
  ['given no answer on a record page', RECORD_DOOR, NO_ANSWER, 'Outcome unknown', 'Waiting for you', [WAITING_PATH]],
  ['given no answer on a Waiting item', OPENED_ITEM_DOOR, NO_ANSWER, 'Outcome unknown', 'Waiting for you', []],
])('ownerReply__when_a_write_is_%s__then_its_outcome_links_the_waiting_list_only_where_the_page_has_no_next_of_its_own', async (_case, door, answer, landsOn, linkText, links) => {
  scriptApi({ ...replies(PREVIEWED, answer), [TARGET_READ]: door.target });
  const { global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await confirmThrough(page, door.approve);

  await buttonNamed(page, 'Record it').trigger('click');

  await vi.waitFor(() => expect(headings(page)).toContain(landsOn));
  expect(page.findAll('a').filter((link) => link.text() === linkText).map((link) => link.attributes('href'))).toEqual(links);
});

// Refused because memory holds another text than the page: the reason stays, and the record around the form is the one memory holds.
test('ownerReply__when_harness_owner_refuses_a_preview_because_the_text_changed__then_the_record_above_the_form_shows_the_new_text', async () => {
  const scripted = replies(TEXT_CHANGED, WRITTEN);
  scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);
  await vi.waitFor(() => buttonNamed(page, RECORD_DOOR.approve));
  scripted[DECISION_READ] = ok({ ...DECISION, sections: [{ name: 'Decision', text: NEW_TEXT }] });

  await press(page, RECORD_DOOR.approve);

  await vi.waitFor(() => expect(page.text()).toContain(NEW_TEXT));
  expect(page.get('[role="alert"]').text()).toBe(CHANGED_SAID);
});

test('ownerReply__when_the_owner_works_elsewhere_while_his_reply_is_written__then_the_outcome_does_not_take_the_focus', async () => {
  const written = heldReply(WRITTEN);
  scriptApi(replies(PREVIEWED, written.reply));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global, attachTo: document.body });
  const elsewhere = mount(OwnerReply, { props: { ...FORM_PROPS, id: OTHER_DECISION_ID }, global, attachTo: document.body });
  await confirmThrough(form, AGREE);
  await press(form, 'Record it');
  await (await vi.waitFor(() => buttonNamed(elsewhere, OWN_WORDS))).trigger('click');
  elsewhere.get('textarea').element.focus();

  written.release();

  await vi.waitFor(() => expect(headings(form)).toContain('Recorded'));
  expect(document.activeElement).toBe(elsewhere.get('textarea').element);
});

test('ownerReply__when_words_are_typed_while_their_preview_is_on_its_way__then_the_confirm_step_shows_the_words_that_were_sent', async () => {
  const preview = heldReply(PREVIEWED);
  const { form } = await openCompactForm(preview.reply);
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);
  await press(form, 'Preview');

  await form.get('textarea').setValue(`${WORDS} Or three.`);
  preview.release();

  await vi.waitFor(() => buttonNamed(form, 'Record it'));
  expect(form.findAll('dd').map((value) => value.text())).toContain(WORDS);
});

test('waitingScreen__when_the_address_changes_after_a_reply_was_sent__then_the_new_list_s_first_row_opens', async () => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: FIRST_ITEM_DOOR.target, [QUESTION_READ]: ok(ANSWERED_QUESTION) };
  scriptApi(scripted);
  const { router, global } = await screenSetup(FIRST_ITEM_DOOR.path, OWNER_PLACE);
  const page = FIRST_ITEM_DOOR.open(global);
  await writeThrough(page, FIRST_ITEM_DOOR.approve);
  Object.assign(scripted, { [WAITING_READ]: ok({ items: AFTER_WRITE_ITEMS }), [TARGET_READ]: OTHER_QUESTION_TARGET });

  await router.push(`${WAITING_PATH}?type=owner-question`);  // a type chip

  await vi.waitFor(() => expect(page.find(paneOf(OTHER_QUESTION_ID)).exists()).toBe(true));
  expect(headings(page)).not.toContain('Recorded');
  expect(page.get('article').text()).toContain(OTHER_QUESTION_ID);  // the record under the ask, not the one replied to
});

const NO = '✕ no, the answer is…';
const NARROW = 'Narrow it…';

async function openCompactForm(previewAnswer: ScriptedReply = PREVIEWED, writeAnswer: ScriptedReply = WRITTEN) {
  const scripted = replies(previewAnswer, writeAnswer);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { ...FORM_PROPS, compact: true }, global });
  await vi.waitFor(() => buttonNamed(form, NO));
  return { form, sent, scripted };
}

test.each([[NO, 'no'], [NARROW, 'clarify']])('ownerReply__when_the_words_for_%s_are_blank__then_nothing_is_previewed_until_some_are_typed', async (button, verdict) => {
  const { form, sent } = await openCompactForm();
  await press(form, button);

  await form.get('textarea').setValue('  \n ');
  await press(form, 'Preview');
  await form.get('textarea').setValue(WORDS);
  await press(form, 'Preview');

  expect(sentTo(sent, PREVIEWS)).toEqual([{ kind: 'verdict', decision_id: DECISION_ID, verdict, rec_tag: SHOWN_TAG, words: WORDS, csrf: CSRF }]);
});

test('ownerReply__when_the_compact_words_box_is_closed_by_its_button__then_it_opens_again_with_the_same_words', async () => {
  const { form } = await openCompactForm();
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);

  await press(form, NO);
  expect(form.find('textarea').exists()).toBe(false);
  await press(form, NARROW);

  expect(form.get('textarea').element.value).toBe(WORDS);
});

test('ownerReply__when_the_owner_steps_back_from_a_compact_confirm__then_the_box_he_typed_in_stands_open_with_his_words', async () => {
  const { form } = await openCompactForm();
  await press(form, NARROW);
  await form.get('textarea').setValue(WORDS);

  await press(form, 'Preview', 'Back');

  expect([form.find('[aria-expanded="true"]').exists() && form.get('[aria-expanded="true"]').text(), form.findAll('textarea').map((box) => box.element.value)])
    .toEqual([NARROW, [WORDS]]);
});

test.each<[string, ScriptedReply, ScriptedReply, readonly string[], string, readonly string[], readonly string[]]>([
  ['written', PREVIEWED, WRITTEN, ['Record it'], 'Recorded', [], ['sent', 'settled']],
  ['refused at its preview', TEXT_CHANGED, WRITTEN, [], CHANGED_SAID, ['✓ ok', NO, NARROW, 'Preview'], ['sent']],
  ['refused at its write', PREVIEWED, TEXT_CHANGED, ['Record it'], 'Not written', ['Preview again'], ['sent']],
  ['given no answer', PREVIEWED, NO_ANSWER, ['Record it'], 'Outcome unknown', [], ['sent', 'settled']],
])('ownerReply__when_a_compact_verdict_is_%s__then_the_form_and_its_page_are_told_so', async (_case, previewed, answer, writes, says, buttonsLeft, told) => {
  const { form } = await openCompactForm(previewed, answer);
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);

  await press(form, 'Preview', ...writes);

  expect(form.text()).toContain(says);
  expect([form.findAll('button').map((button) => button.text()), ['sent', 'settled'].filter((name) => form.emitted(name))]).toEqual([buttonsLeft, told]);
});

test.each<[string, ScriptedReply, ScriptedReply, readonly string[], readonly string[]]>([
  ['its preview', TEXT_CHANGED, WRITTEN, ['Preview'], ['Preview']],
  ['its write', PREVIEWED, TEXT_CHANGED, ['Preview', 'Record it'], ['Preview again', 'Preview']],
])('ownerReply__when_%s_is_refused_because_the_text_changed__then_the_next_preview_binds_to_the_new_text_with_the_same_words', async (_case, previewed, answer, refused, again) => {
  const { form, sent, scripted } = await openCompactForm(previewed, answer);
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);
  scripted[TARGET_READ] = ok({ ...(TARGET.body as ReplyTargetReply), rec_tag: 'rec:98fc9c07' });

  await press(form, ...refused, ...again);

  expect(sentTo(sent, PREVIEWS)).toMatchObject([{ rec_tag: SHOWN_TAG }, { rec_tag: 'rec:98fc9c07', words: WORDS }]);
});

const CARD_DOOR: Door = {
  path: RECORD_PATH, open: (global) => mount(OwnerReply, { props: { ...FORM_PROPS, compact: true }, global }), target: TARGET, approve: '✓ ok',
};

// The record was settled elsewhere while the owner had the form open. opening: what he presses before he types; typed: his words, if any.
test.each<[string, Door, readonly string[], string, string, string]>([
  ['a record page', RECORD_DOOR, [OWN_WORDS], WORDS, 'Reject with these words', 'D-T-9102 is active'],
  ['a digest card', CARD_DOOR, [NO], WORDS, 'Preview', 'D-T-9102 is active'],
  ['a Waiting item', OPENED_ITEM_DOOR, [OWN_WORDS], WORDS, 'Answer and close', `${QUESTION_ID} is already answered`],
  ['a record page with nothing typed', RECORD_DOOR, [], '', AGREE, 'D-T-9102 is active'],
])('ownerReply__when_a_preview_on_%s_is_refused_and_its_record_is_then_not_found__then_the_reason_and_the_typed_words_stay_without_the_form', async (_case, door, opening, typed, send, reason) => {
  const scripted = { ...replies(refusedFor(409, 'cli', reason), WRITTEN), [TARGET_READ]: door.target };
  scriptApi(scripted);
  const { global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await vi.waitFor(() => buttonNamed(page, door.approve));
  for (const button of opening) await press(page, button);
  if (typed !== '') await page.get('textarea[name="words"]').setValue(typed);
  Object.assign(scripted, { [TARGET_READ]: NOT_FOUND, [WAITING_READ]: ok({ items: AFTER_WRITE_ITEMS }) });
  const form = door === CARD_DOOR ? page : page.getComponent(OwnerReply);

  await press(page, send);

  await vi.waitFor(() => expect(form.findAll('button')).toHaveLength(0));
  const block = form.find(PICK_BLOCK);
  const underBlock = form.text().slice(block.exists() ? block.text().length : 0);
  expect([underBlock, form.find('textarea').exists()]).toEqual([`${reason}. Nothing was written.${typed === '' ? '' : `What you typed${typed}`}`, false]);
});

test('ownerReply__when_the_owner_answers_in_his_own_words__then_the_box_opens_on_the_press_and_keeps_them', async () => {
  scriptApi({ ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: QUESTION_TARGET });
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { ...FORM_PROPS, id: QUESTION_ID }, global });
  await vi.waitFor(() => buttonNamed(form, OWN_WORDS));
  const openedByItself = form.find('textarea').exists();

  await press(form, OWN_WORDS);
  await form.get('textarea').setValue(WORDS);
  await press(form, OWN_WORDS);
  const leftOpen = form.find('textarea').exists();
  await press(form, OWN_WORDS);

  expect(form.text()).not.toContain('What you typed');
  expect([openedByItself, leftOpen, form.get('textarea').element.value]).toEqual([false, false, WORDS]);
});

test('ownerReply__when_a_login_that_ended_is_live_again__then_the_compose_step_keeps_the_words_and_no_longer_says_it_has_ended', async () => {
  const scripted = replies(PREVIEWED, WRITTEN);
  endLoginOn(scripted, PREVIEWS);
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await (await vi.waitFor(() => buttonNamed(form, OWN_WORDS))).trigger('click');
  await form.get('textarea').setValue(WORDS);
  await press(form, 'Reject with these words');
  await vi.waitFor(() => expect(form.text()).toContain('Locked.'));
  scripted[SESSION_READ] = UNLOCKED;  // from another tab

  await queryClient.invalidateQueries();

  await vi.waitFor(() => expect(form.find('textarea').exists()).toBe(true));
  expect([form.get('textarea').element.value, form.find('[role="alert"]').exists()]).toEqual([WORDS, false]);
});

const targetWith = (change: Partial<ReplyTargetReply>): ScriptedReply => ok({ ...(TARGET.body as ReplyTargetReply), ...change });

// The form is taken away once before he types too, so the box is seen to need words.
test.each<[string, Readonly<Record<string, ScriptedReply>>, string]>([
  ['the text he answers goes', { [TARGET_READ]: targetWith({ bound_text: '', rec_tag: 'rec:none', recommends: false }) },
    "Your verdictThis one cannot be answered here: answer it in Helm's chat."],
  ['the digest no longer lists the decision', { [TARGET_READ]: targetWith({ digest_day: null }) },
    "Your verdictNot open yet. A verdict becomes possible when Helm's next daily digest lists this decision."],
  ['his login ends', { [SESSION_READ]: LOCKED }, 'Locked. Unlock to answer here.'],
])('ownerReply__when_%s_while_he_types__then_his_words_stand_under_the_line_that_says_why_there_is_no_form', async (_case, closing, line) => {
  const scripted: Record<string, ScriptedReply> = { ...replies(PREVIEWED, WRITTEN), ...closing };
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await vi.waitFor(() => expect(form.text()).toContain(line));
  const withNothingTyped = form.text();
  Object.assign(scripted, { [TARGET_READ]: TARGET, [SESSION_READ]: UNLOCKED });
  await queryClient.invalidateQueries();
  await (await vi.waitFor(() => buttonNamed(form, OWN_WORDS))).trigger('click');
  await form.get('textarea').setValue(WORDS);
  Object.assign(scripted, closing);

  await queryClient.invalidateQueries();

  await vi.waitFor(() => expect(form.find('textarea').exists()).toBe(false));
  expect([withNothingTyped, form.text()]).toEqual([line, `${line}What you typed${WORDS}`]);
});

test('ownerReply__when_his_words_were_refused_at_the_write_and_the_record_is_then_not_found__then_they_show_once_as_what_he_sent', async () => {
  const scripted = replies(PREVIEWED, TEXT_CHANGED);
  scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await (await vi.waitFor(() => buttonNamed(form, OWN_WORDS))).trigger('click');
  await form.get('textarea').setValue(WORDS);
  await press(form, 'Reject with these words');
  scripted[TARGET_READ] = NOT_FOUND;

  await press(form, 'Record it');

  expect([form.text().includes('What you sent'), form.text().split(WORDS)]).toEqual([true, [expect.any(String), expect.any(String)]]);
});

test('waitingScreen__when_a_re_read_drops_the_item_the_owner_is_typing_on__then_the_item_stays_open_with_his_words', async () => {
  const scripted: Record<string, ScriptedReply> = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: QUESTION_TARGET, [QUESTION_READ]: ok(QUESTION_ENTRY.record) };
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(OPENED_ITEM_DOOR.path, OWNER_PLACE);
  const page = OPENED_ITEM_DOOR.open(global);
  await (await vi.waitFor(() => buttonNamed(page, OWN_WORDS))).trigger('click');
  await page.get('textarea').setValue(WORDS);
  scripted[WAITING_READ] = ok({ items: AFTER_WRITE_ITEMS });

  await queryClient.invalidateQueries();
  await flushPromises();

  expect([page.find(`#r-${QUESTION_ID}`).exists(), page.find(QUESTION_PANE).exists(), page.find('textarea').exists() && page.get('textarea').element.value])
    .toEqual([false, true, WORDS]);
});

const WITH_OPTIONS = record('question', QUESTION_ID, 'billing', null,
  { Question: 'May we?', 'Options the team sees': '- A. Post them.\n- B. Email them.', 'What the team would do': 'Send them by email.' });

test('ownerReply__when_the_bound_text_is_not_the_one_the_page_read__then_the_block_shows_all_of_the_bound_one_under_the_options_and_he_agrees_with_its_tag', async () => {
  const sent = scriptApi({ ...replies(PREVIEWED, WRITTEN), [QUESTION_READ]: ok(WITH_OPTIONS), [TARGET_READ]: questionTarget(QUESTION_ID, '- Sending => by email\nThe post takes a week.', SHOWN_TAG) });
  const { global } = await screenSetup(`/questions/${QUESTION_ID}`, OWNER_PLACE);
  const page = mount(RecordScreen, { props: { collection: 'questions', id: QUESTION_ID }, global });
  await vi.waitFor(() => buttonNamed(page, AGREE));
  const shown = page.get(PICK_BLOCK).findAll('li, p').map((part) => part.text());

  await press(page, AGREE);

  expect([shown, sentTo(sent, PREVIEWS)]).toEqual([['A. Post them.', 'B. Email them.', 'Sendingby email', "team's pickThe post takes a week."],
    [{ kind: 'answer', question_id: QUESTION_ID, mode: 'approve', rec_tag: SHOWN_TAG, csrf: CSRF }]]);
});

const NO_PICK_ITEM = entry('owner-question', record('question', QUESTION_ID, 'billing', null, { Question: 'May we?', 'What the team would do': 'none' }));

// boundText: what the server gives for it: nothing for a bare none, any other text as written.
test.each<[string, Door, string]>([
  ['a record page', RECORD_DOOR, 'none.'],
  ['a Waiting item', OPENED_ITEM_DOOR, ''],
])('ownerReply__when_the_team_gave_no_recommendation_on_%s__then_the_block_says_so_and_only_his_own_words_are_offered', async (_case, door, boundText) => {
  scriptApi({ ...replies(PREVIEWED, WRITTEN), [WAITING_READ]: ok({ items: [NO_PICK_ITEM] }),
    [TARGET_READ]: ok({ ...(door.target.body as ReplyTargetReply), bound_text: boundText, recommends: false }) });
  const { global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);

  await vi.waitFor(() => buttonNamed(page, OWN_WORDS));

  const form = page.getComponent(OwnerReply);
  expect([form.get(PICK_BLOCK).text(), form.findAll('button').map((button) => button.text())])
    .toEqual(["What you decide · team's pickThe team gave no recommendation.", [OWN_WORDS]]);
});

test('ownerReply__when_the_owner_confirms__then_the_sentence_he_decides_on_stands_in_the_form_once', async () => {
  scriptApi(replies(PREVIEWED, WRITTEN));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const page = RECORD_DOOR.open(global);

  await confirmThrough(page, AGREE);

  expect(page.getComponent(OwnerReply).text().split('Archive after a year.')).toHaveLength(2);
});

const questionUnder = (status: string, change: Partial<RecordReply> = {}): RecordReply => ({ ...WITH_OPTIONS,
  related: [{ ...relatedRecord('escalations', ESCALATION_ID, null), kind: 'escalation', status }], ...change });
const ESCALATED = questionUnder('open');
const ANSWERED_AFTER_ESCALATION = questionUnder('closed', { status: 'answered',
  answer: { decision: OTHER_DECISION_ID, replaced: null, answered_by: null, answered_at: null, text: 'Post them.' } });
const ESCALATION = reply('escalation', {}, { id: ESCALATION_ID, status: 'open', sections: [{ name: 'Recommendation', text: 'Use the reserve.' }] });

async function openRecord(record: RecordReply, session: ScriptedReply, target: ScriptedReply, sign: string): Promise<VueWrapper> {
  const collection = RECORD_COLLECTIONS[record.kind];
  scriptApi({ ...replies(PREVIEWED, WRITTEN), [SESSION_READ]: session, [TARGET_READ]: target, [`GET /api/${collection}/{record_id}`]: ok(record) });
  const { global } = await screenSetup(`/${collection}/${record.id}`, OWNER_PLACE);
  const page = mount(RecordScreen, { props: { collection, id: record.id }, global });
  await vi.waitFor(() => expect(page.text()).toContain(sign));
  return page;
}

test.each<[string, RecordReply, ScriptedReply, ScriptedReply, string, readonly string[]]>([
  ['the page knows the escalation and is locked', ESCALATED, LOCKED, ESCALATION_TARGET, 'Locked.', ['/escalations/E-9001']],
  ['the page was read before the escalation', QUESTION_ENTRY.record, UNLOCKED, ESCALATION_TARGET, AGREE, ['/escalations/E-9001']],
  ['the page was read before the escalation closed', ESCALATED, UNLOCKED, QUESTION_TARGET, AGREE, []],
  ['the page is the escalation\'s own', ESCALATION, UNLOCKED, ESCALATION_TARGET, AGREE, []],
])('ownerReply__when_%s__then_the_block_links_the_escalation_only_on_a_question_that_stands_under_it', async (_case, record, session, target, sign, links) => {
  const page = await openRecord(record, session, target, sign);

  expect(page.get(PICK_BLOCK).findAll('a').map((link) => link.attributes('href'))).toEqual(links);
});

test.each<[string, RecordReply, string]>([
  ['stands under an open escalation', ESCALATED, 'This question is escalated as E-9001.'],
  ['was answered and its escalation closed', ANSWERED_AFTER_ESCALATION, "A. Post them.B. Email them.team's pickSend them by email."],
])('ownerReply__when_a_locked_page_s_question_%s__then_the_block_holds_its_own_options_and_pick_unless_an_open_escalation_took_them_over', async (_case, record, held) => {
  const page = await openRecord(record, LOCKED, NOT_FOUND, 'Locked.');

  expect(page.get(PICK_BLOCK).text()).toBe(`What you decide · team's pick${held}`);
});

const HELD_DEFAULT = entry('held-default', WITH_OPTIONS, { bound: { id: 'D-L-9001', kind: 'decision' }, bound_section: 'Decision', verdict: true,
  held_answer: record('decision', 'D-L-9001', 'billing', null, { Decision: 'Email them this year.' }) });

// typed: what he has in the box as the target is read again, before the list is.
test.each<[string, WaitingEntry, ScriptedReply, string, string, readonly string[], readonly string[]]>([
  ['was escalated while he typed a letter, which now names an option of the escalation', entry('owner-question', WITH_OPTIONS), UNLOCKED, 'B', 'Use the reserve.', [], ['B']],
  ['is held for his verdict, which names no option, on a locked page', HELD_DEFAULT, LOCKED, '', 'Email them this year.', ['A. Post them.', 'B. Email them.'], []],
])('waitingScreen__when_a_question_%s__then_the_block_lists_the_question_s_options_only_if_no_letter_can_be_misread', async (_case, item, session, typed, decided, options, words) => {
  const scripted: Record<string, ScriptedReply> = { ...replies(PREVIEWED, WRITTEN), [SESSION_READ]: session, [TARGET_READ]: QUESTION_TARGET,
    [QUESTION_READ]: ok(WITH_OPTIONS), [WAITING_READ]: ok({ items: [item] }) };
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(OPENED_ITEM_DOOR.path, OWNER_PLACE);
  const page = OPENED_ITEM_DOOR.open(global);
  await vi.waitFor(() => expect(page.find(PICK_BLOCK).exists()).toBe(true));
  if (typed !== '') {
    await (await vi.waitFor(() => buttonNamed(page, OWN_WORDS))).trigger('click');
    await page.get('textarea').setValue(typed);
  }
  scripted[TARGET_READ] = ESCALATION_TARGET;

  await queryClient.invalidateQueries();

  await vi.waitFor(() => expect(page.get(PICK_BLOCK).text()).toContain(decided));
  expect([page.findAll(`${PICK_BLOCK} li`).map((row) => row.text()), page.findAll<HTMLTextAreaElement>('textarea[name="words"]').map((box) => box.element.value)]).toEqual([options, words]);
});
