import { flushPromises, mount, type GlobalMountOptions, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { computed } from 'vue';
import type { Router } from 'vue-router';
import type { CliResult, PreviewReply, ReplyTargetReply } from '../api/owner';
import { problemSentence } from '../api/problems';
import type { OwnerDecidesReply, ThreadPage, WaitingEntry } from '../api/resources';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import { WAITING_PATH } from '../paths';
import { reply } from '../record/replyFixtures';
import RecordScreen from '../screens/RecordScreen.vue';
import WaitingScreen from '../screens/WaitingScreen.vue';
import { entry, record } from '../waiting/waitingFixtures';
import type { PagePlace } from './ownerOrigin';
import { NO_ANSWER_HEADING } from './ownerSentences';
import OwnerReply from './OwnerReply.vue';
import {
  buttonNamed, CSRF, heldInTheBrowser, heldReply, LOCKED, LOOPBACK_PLACE, NO_ANSWER, NOT_FOUND, ok, OWNER_PLACE, press, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED,
  WRITES_OFF, WRITES_ON, type ScriptedReply,
} from './screenRuns';

const DECISION_ID = 'D-T-9102';
const RECORD_PATH = `/decisions/${DECISION_ID}`;
const SHOWN_TAG = 'rec:dd0a9124';
const WORDS = 'Archive them after two years.';
const CYRILLIC_WORDS = 'а'.repeat(1400);  // well inside 2000 characters, and 8,400 bytes once urlencoded (%D0%B0 each)
// The CLI's own words for a changed text; test_owner_preview.py holds the real CLI to them.
const CHANGED = 'D-T-9102 changed after the page showed it: you saw rec:dd0a9124; it is now rec:51ab66d6. Reload and read it again';
const CHANGED_SAID = 'The text you reply to changed after this page was opened, so nothing was written. '
  + 'Send your reply again: you see the new text before anything is recorded.';
const HAND_OFF = 'harness web is not taking owner writes now, so nothing was sent; start harness web and try again';
const CRASHED = { status: 500, body: { type: 'about:blank', title: 'x', status: 500 } };  // answered, but with no reason: no gate refused it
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

const PREVIEWED = ok({ result: cliResult({ status: 'preview', preview: { statement: STATEMENT, answer: '', files: [`decisions/${DECISION_ID}.md`],
  source: `the owner via control plane; ${SHOWN_TAG}` } }), confirm: CONFIRM } satisfies PreviewReply);
const WRITTEN = ok(cliResult({ commits: ['c0ffee1'], records: [{ step: 'verdict', id: DECISION_ID, commit: 'c0ffee1' }],
  echo: `Recorded via control plane: ${DECISION_ID} = 'ok'` }));

const DECISION_READ = 'GET /api/decisions/{record_id}';
const TASK_READ = 'GET /api/tasks/{record_id}';
const WAITING_READ = 'GET /api/waiting';
const SETTINGS_READ = 'GET /api/settings';
const DECIDES_READ = 'GET /api/waiting/decides/{record_id}';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const NO_THREAD = ok({ total: 0, entries: [], older: null } satisfies ThreadPage);
const OWNER_DECIDES = ok({ decides: true } satisfies OwnerDecidesReply);
const NOTHING_TO_DECIDE = ok({ decides: false } satisfies OwnerDecidesReply);
const NARROW_HIDDEN = 'max-wide:hidden';
const SETTINGS = ok({ pr_url_base: null, pr_repo_name: '' });
const DECISION = reply('decision', {}, { id: DECISION_ID, status: 'pending-review' });
const ANSWERED_DECISION = reply('decision', {}, { id: DECISION_ID, status: 'active' });
const LISTED = entry('decision', DECISION, { verdict: true, bound_section: 'Decision' });
const QUESTION_ID = 'Q-billing-9101';
const OTHER_QUESTION_ID = 'Q-billing-9106';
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
  await vi.waitFor(() => buttonNamed(page, 'Write it'));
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
  target: TARGET, approve: 'Confirm',
};
/** The Waiting pane that holds one item. */
const paneOf = (recordId: string): string => `section[aria-label="${recordId}"]`;
const QUESTION_PANE = paneOf(QUESTION_ID);
const OPENED_ITEM_DOOR: Door = {
  path: `${WAITING_PATH}?open=${QUESTION_ID}`, open: (global) => mount(WaitingScreen, { global }), target: QUESTION_TARGET, approve: 'Approve',
};
const FIRST_ITEM_DOOR: Door = { ...OPENED_ITEM_DOOR, path: WAITING_PATH };
const MODULE_ITEM_DOOR: Door = { ...OPENED_ITEM_DOOR, path: `${WAITING_PATH}?module=billing&open=${QUESTION_ID}` };

function headings(page: Pick<VueWrapper, 'findAll'>): readonly string[] {
  return page.findAll('h2').map((heading) => heading.text());
}

async function writeThrough(page: VueWrapper, approve: string): Promise<void> {
  await confirmThrough(page, approve);
  await buttonNamed(page, 'Write it').trigger('click');
  await vi.waitFor(() => expect(headings(page)).toContain('Written'));
}

afterEach(() => {
  vi.restoreAllMocks();
});

test.each<[string, string, ScriptedReply, string]>([
  ['a stale csrf token', WORDS, refusedFor(403, 'csrf'), 'you do not need to reload'],
  ['an ended login', WORDS, refusedFor(403, 'session'), 'Unlock again'],
  ['a refusal of harness owner', WORDS, refusedFor(409, 'cli', CHANGED), CHANGED_SAID],
  ['words past the size an owner body may have', CYRILLIC_WORDS, refusedFor(413, 'too large'), 'Shorten your words'],
])('ownerReply__when_the_preview_is_refused_for_%s__then_the_compose_step_says_why', async (_case, typed, answer, says) => {
  const sent = scriptApi(replies(answer, WRITTEN));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await vi.waitFor(() => expect(form.find('textarea').exists()).toBe(true));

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
    await (await vi.waitFor(() => buttonNamed(form, 'Confirm'))).trigger('click');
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
  await confirmThrough(form, 'Confirm');

  await buttonNamed(form, 'Write it').trigger('click');

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ)).toHaveLength(2));
});

test.each<[string, ScriptedReply, string, string]>([
  ['refused for its confirm', refusedFor(403, 'confirm'), 'does not match the preview', 'Not written'],
  ['refused as spent', refusedFor(409, 'confirm spent'), 'already used', 'Not written'],
  ['refused by the hand-off', refusedFor(409, 'cli', HAND_OFF), HAND_OFF, 'Not written'],
  ['written', WRITTEN, 'Helm will post', 'Written'],
  ['stopped part-way', ok(cliResult({ status: 'stopped', reason: 'the second commit failed' })), 'Part of this was written', 'Stopped part-way'],
  ['given no answer', NO_ANSWER, 'nothing is known', 'Outcome unknown'],
  ['answered with a crash and no reason', CRASHED, 'nothing is known', 'Outcome unknown'],
])('ownerReply__when_the_write_is_%s__then_the_form_says_what_happened', async (_case, answer, says, landsOn) => {
  const sent = scriptApi(replies(PREVIEWED, answer));
  const { router, global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await confirmThrough(form, 'Confirm');
  const confirmStep = form.text();
  const writeIt = buttonNamed(form, 'Write it');

  await Promise.all([writeIt.trigger('click'), writeIt.trigger('click')]);  // a double click: both land before any answer

  await vi.waitFor(() => expect(form.text()).toContain(says));
  const buttonsLeft = form.findAll('button').map((button) => button.text());
  const claimsNothingWritten = form.text().includes('Nothing was written');
  const claimsPartWritten = form.text().includes('Part of this was written');
  const onlyAnAnsweredRefusalCanSayIt = landsOn === 'Not written';  // with no answer, or a crash, a write may have landed
  expect([confirmStep.includes(`${DECISION_ID} · ok`) && confirmStep.includes(SHOWN_TAG), sentTo(sent, WRITES), heldInTheBrowser(CONFIRM, router),
    form.get('h2').text(), buttonsLeft, claimsNothingWritten, claimsPartWritten])
    .toEqual([true, [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'ok', rec_tag: SHOWN_TAG, csrf: CSRF, confirm: CONFIRM }], false, landsOn,
      onlyAnAnsweredRefusalCanSayIt ? ['Preview again'] : [], onlyAnAnsweredRefusalCanSayIt, landsOn === 'Stopped part-way']);
});

// With the outcome's links off, what is left on screen is its own line, and none of them may send the owner to Waiting for you.
test.each<[string, ScriptedReply, string]>([
  ['given no answer', NO_ANSWER, 'nothing is known'],
  ['refused as spent', refusedFor(409, 'confirm spent'), 'already used'],
  ['stopped part-way', ok(cliResult({ status: 'stopped', reason: 'the second commit failed' })), 'Part of this was written'],
])('ownerReply__when_a_write_is_%s__then_its_line_does_not_send_the_owner_to_waiting_for_you', async (_case, answer, says) => {
  scriptApi(replies(PREVIEWED, answer));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { ...FORM_PROPS, nextLink: false }, global });
  await confirmThrough(form, 'Confirm');

  await buttonNamed(form, 'Write it').trigger('click');

  await vi.waitFor(() => expect(form.text()).toContain(says));
  expect(form.text()).not.toContain('Waiting for you');
});

test.each<[string, Door, Readonly<Record<string, ScriptedReply>>, (page: VueWrapper, router: Router) => Promise<unknown>, string]>([
  ['a record page is given another record', RECORD_DOOR, { [DECISION_READ]: ok(OTHER_DECISION), [TARGET_READ]: OTHER_DECISION_TARGET },
    (page) => page.setProps({ collection: 'decisions', id: OTHER_DECISION_ID }), OTHER_DECISION_ID],
  ['the Waiting screen opens the next item', OPENED_ITEM_DOOR, { [TARGET_READ]: OTHER_QUESTION_TARGET },
    (_page, router) => router.push(`${WAITING_PATH}?open=${OTHER_QUESTION_ID}`), OTHER_QUESTION_ID],
])('ownerReply__when_%s_during_a_confirm__then_the_confirm_and_its_token_are_dropped', async (_case, door, nextReplies, moveOn, nextId) => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: door.target };
  const sent = scriptApi(scripted);
  const { router, global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await confirmThrough(page, door.approve);
  Object.assign(scripted, nextReplies);

  await moveOn(page, router);

  await vi.waitFor(() => expect(page.text()).toContain(`text of ${nextId}`));  // the next record's own compose step
  expect([page.findAll('button').some((button) => button.text() === 'Write it'), sentTo(sent, WRITES)]).toEqual([false, []]);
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
// address: where the page stands once the next reads have landed.
test.each<[string, Door, string | null, readonly WaitingEntry[], string]>([
  ['a record page', RECORD_DOOR, null, AFTER_WRITE_ITEMS, RECORD_PATH],
  ['the first Waiting item, which no address names', FIRST_ITEM_DOOR, QUESTION_PANE, AFTER_WRITE_ITEMS, WAITING_PATH],
  ['the module filter\'s last Waiting item', MODULE_ITEM_DOOR, QUESTION_PANE, NO_BILLING_LEFT, `${WAITING_PATH}?open=${QUESTION_ID}`],
])('ownerReply__when_a_reply_was_written_from_%s__then_its_outcome_stays_whatever_the_next_reads_say', async (_case, door, pane, left, address) => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: door.target };
  scriptApi(scripted);
  const { router, global, queryClient } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await writeThrough(page, door.approve);
  // The next reads: the server finds nothing left to decide, the decision is answered and the written item waits no more.
  Object.assign(scripted, { [TARGET_READ]: NOT_FOUND, [DECISION_READ]: ok(ANSWERED_DECISION), [WAITING_READ]: ok({ items: left }) });

  await queryClient.invalidateQueries();
  await flushPromises();

  expect([headings(page), page.find(paneOf(OTHER_MODULE_ID)).exists(), router.currentRoute.value.fullPath])
    .toEqual([expect.arrayContaining(['Written']), false, address]);
  if (pane !== null) expect(page.get(pane).classes(NARROW_HIDDEN)).toBe(false);
});

test.each<[string, Door, PagePlace, ScriptedReply, ScriptedReply, string, readonly string[], Readonly<Record<string, ScriptedReply>>?]>([
  ['owner writes are off', RECORD_DOOR, OWNER_PLACE, WRITES_OFF, UNLOCKED, '~/project/.env', []],
  ['a record page is off the owner host', RECORD_DOOR, LOOPBACK_PLACE, WRITES_ON, UNLOCKED, 'Open this reply there:',
    [`http://helm-cp.localhost:18800${RECORD_PATH}`]],
  ['an opened Waiting item is off the owner host', OPENED_ITEM_DOOR, LOOPBACK_PLACE, WRITES_ON, UNLOCKED, 'Open this reply there:',
    [`http://helm-cp.localhost:18800${WAITING_PATH}?open=${QUESTION_ID}`]],
  ['no login is active', RECORD_DOOR, OWNER_PLACE, WRITES_ON, LOCKED, 'Locked.', ['/unlock']],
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
test.each<[string, readonly ScriptedReply[], string, readonly string[]]>([
  ['stays ended', [WRITES_OFF], '~/project/.env', []],
  ['comes back', [WRITES_OFF, WRITES_ON], 'This decision waits for your approval', ['Confirm', 'Reject with these words', 'Ask to clarify']],  // the compose step, not the old confirm
])('ownerReply__when_owner_access_ends_during_a_confirm_and_%s__then_no_write_it_is_left_from_that_confirm', async (_case, accessReads, says, buttonsLeft) => {
  const scripted = replies(PREVIEWED, WRITTEN);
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
  expect([page.findComponent(OwnerReply).findAll('button').map((button) => button.text()), sentTo(sent, WRITES)]).toEqual([buttonsLeft, []]);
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

  await vi.waitFor(() => expect(page.text()).toContain('This decision waits for your approval'));
  expect([page.findComponent(OwnerReply).findAll('button').map((button) => button.text()), sentTo(sent, PREVIEWS).length, sentTo(sent, WRITES)])
    .toEqual([['Confirm', 'Reject with these words', 'Ask to clarify'], 1, []]);
});

test('ownerReply__when_a_re_read_finds_the_server_down_during_a_confirm__then_the_confirm_stays_and_says_the_server_is_down', async () => {
  const scripted = replies(PREVIEWED, WRITTEN);
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await confirmThrough(form, 'Confirm');
  scripted[TARGET_READ] = NO_ANSWER;

  await queryClient.invalidateQueries();
  await flushPromises();

  expect([form.findAll('button').map((button) => button.text()), form.text().includes(SERVER_DOWN_WORDS)]).toEqual([['Write it', 'Back'], true]);
});

// The frame says the same sentence when its own reads find the server down, so the form leaves it out then.
test.each<[string, string | undefined, boolean]>([
  ['the frame is silent', undefined, true],
  ['the frame says it already', problemSentence({ kind: 'server-down' }), false],
])('ownerReply__when_a_re_read_finds_the_server_down_and_%s__then_the_form_says_so_only_where_the_frame_does_not', async (_case, frameSays, formSays) => {
  const scripted = replies(PREVIEWED, WRITTEN);
  scriptApi(scripted);
  const { global, queryClient } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const framed = { ...global, provide: { ...global.provide, [FRAME_PROBLEM_SENTENCE as symbol]: computed(() => frameSays) } };
  const form = mount(OwnerReply, { props: FORM_PROPS, global: framed });
  await vi.waitFor(() => buttonNamed(form, 'Confirm'));
  scripted[TARGET_READ] = NO_ANSWER;

  await queryClient.invalidateQueries();
  await flushPromises();

  expect(form.text().includes(SERVER_DOWN_WORDS)).toBe(formSays);
});

// A Waiting pane has its own Next, which keeps the filters and the kept item; a bare Waiting address would drop both.
test.each<[string, Door, ScriptedReply, string, string, readonly string[]]>([
  ['written from a record page', RECORD_DOOR, WRITTEN, 'Written', 'Next item', [WAITING_PATH]],
  ['written from a Waiting item', OPENED_ITEM_DOOR, WRITTEN, 'Written', 'Next item', []],
  ['given no answer on a record page', RECORD_DOOR, NO_ANSWER, NO_ANSWER_HEADING, 'Waiting for you', [WAITING_PATH]],
  ['given no answer on a Waiting item', OPENED_ITEM_DOOR, NO_ANSWER, NO_ANSWER_HEADING, 'Waiting for you', []],
])('ownerReply__when_a_write_is_%s__then_its_outcome_links_the_waiting_list_only_where_the_page_has_no_next_of_its_own', async (_case, door, answer, landsOn, linkText, links) => {
  scriptApi({ ...replies(PREVIEWED, answer), [TARGET_READ]: door.target });
  const { global } = await screenSetup(door.path, OWNER_PLACE);
  const page = door.open(global);
  await confirmThrough(page, door.approve);

  await buttonNamed(page, 'Write it').trigger('click');

  await vi.waitFor(() => expect(headings(page)).toContain(landsOn));
  expect(page.findAll('a').filter((link) => link.text() === linkText).map((link) => link.attributes('href'))).toEqual(links);
});

test('waitingScreen__when_the_address_changes_after_a_reply_was_sent__then_the_new_list_s_first_row_opens', async () => {
  const scripted = { ...replies(PREVIEWED, WRITTEN), [TARGET_READ]: FIRST_ITEM_DOOR.target };
  scriptApi(scripted);
  const { router, global } = await screenSetup(FIRST_ITEM_DOOR.path, OWNER_PLACE);
  const page = FIRST_ITEM_DOOR.open(global);
  await writeThrough(page, FIRST_ITEM_DOOR.approve);
  Object.assign(scripted, { [WAITING_READ]: ok({ items: AFTER_WRITE_ITEMS }), [TARGET_READ]: OTHER_QUESTION_TARGET });

  await router.push(`${WAITING_PATH}?type=owner-question`);  // a type chip

  await vi.waitFor(() => expect(page.find(paneOf(OTHER_QUESTION_ID)).exists()).toBe(true));
  expect(headings(page)).not.toContain('Written');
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

test.each<[string, readonly string[]]>([
  ['its button is pressed again', [NO]],
  ['the owner steps back from the confirm', ['Preview', 'Back']],
])('ownerReply__when_the_compact_words_box_closes_because_%s__then_it_opens_again_with_the_same_words', async (_case, closing) => {
  const { form } = await openCompactForm();
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);

  await press(form, ...closing);
  expect(form.find('textarea').exists()).toBe(false);
  await press(form, NARROW);

  expect(form.get('textarea').element.value).toBe(WORDS);
});

test.each<[string, ScriptedReply, ScriptedReply, readonly string[], string, readonly string[], readonly string[]]>([
  ['written', PREVIEWED, WRITTEN, ['Write it'], 'Helm will post', [], ['written']],
  ['refused at its preview', refusedFor(409, 'cli', CHANGED), WRITTEN, [], CHANGED_SAID, ['✓ ok', NO, NARROW, 'Preview'], []],
  ['stopped part-way', PREVIEWED, ok(cliResult({ status: 'stopped' })), ['Write it'], 'Stopped part-way', [], ['unanswered']],
  ['given no answer', PREVIEWED, NO_ANSWER, ['Write it'], NO_ANSWER_HEADING, [], ['unanswered']],
])('ownerReply__when_a_compact_verdict_is_%s__then_the_form_and_its_page_are_told_so', async (_case, previewed, answer, writes, says, buttonsLeft, told) => {
  const { form } = await openCompactForm(previewed, answer);
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);

  await press(form, 'Preview', ...writes);

  expect(form.text()).toContain(says);
  expect([form.findAll('button').map((button) => button.text()), ['written', 'unanswered'].filter((name) => form.emitted(name))]).toEqual([buttonsLeft, told]);
});

test.each<[string, ScriptedReply, ScriptedReply, readonly string[], readonly string[]]>([
  ['its preview', refusedFor(409, 'cli', CHANGED), WRITTEN, ['Preview'], ['Preview']],
  ['its write', PREVIEWED, refusedFor(409, 'cli', CHANGED), ['Preview', 'Write it'], ['Preview again', NO, 'Preview']],
])('ownerReply__when_%s_is_refused_because_the_text_changed__then_the_next_preview_binds_to_the_new_text_with_the_same_words', async (_case, previewed, answer, refused, again) => {
  const { form, sent, scripted } = await openCompactForm(previewed, answer);
  await press(form, NO);
  await form.get('textarea').setValue(WORDS);
  scripted[TARGET_READ] = ok({ ...(TARGET.body as ReplyTargetReply), rec_tag: 'rec:98fc9c07' });

  await press(form, ...refused, ...again);

  expect(sentTo(sent, PREVIEWS)).toMatchObject([{ rec_tag: SHOWN_TAG }, { rec_tag: 'rec:98fc9c07', words: WORDS }]);
});

test.each([['a record page', false, 'Confirm'], ['a digest card', true, '✓ ok']])(
  'ownerReply__when_a_preview_on_%s_is_refused_and_its_record_is_then_not_found__then_the_reason_stays_without_the_form', async (_case, compact, approve) => {
  const scripted = replies(refusedFor(409, 'cli', 'D-T-9102 is active'), WRITTEN);
  scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: { ...FORM_PROPS, compact }, global });
  await vi.waitFor(() => buttonNamed(form, approve));
  scripted[TARGET_READ] = NOT_FOUND;

  await press(form, approve);

  await vi.waitFor(() => expect(form.findAll('button')).toHaveLength(0));
  expect(form.text()).toBe('D-T-9102 is active. Nothing was written.');
});
