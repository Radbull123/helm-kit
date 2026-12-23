// The checklist as the owner uses it on a task's page: who gets buttons, what a click posts, and what the page keeps and says after it.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { OWNER_SESSION_KEY } from '../api/owner';
import { waitingResource, type RecordReply } from '../api/resources';
import { CSRF, heldReply, LOCKED, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON, WRITTEN_CHANGE, type ScriptedReply } from '../owner/screenRuns';
import RecordScreen from '../screens/RecordScreen.vue';
import { checklistRow, reply, type ChecklistRow } from './replyFixtures';

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.restoreAllMocks();
});

const TASK_READ = 'GET /api/tasks/{record_id}';
const CHANGES = 'POST /api/owner/changes';
const FEATURE = { module: 'billing', feature_id: 'BIL-9201' } as const;
const APPROVED = checklistRow('AC-BIL-9301', { state: 'pass', tag: 't1f0c9a7e' });
const WAITING = checklistRow('AC-BIL-9303', { state: null, tag: 't12345678' });
const ADDED = checklistRow('AC-BIL-9305');
const REJECT_APPROVED = '[aria-label="Reject AC-BIL-9301"]';
const APPROVE_WAITING = '[aria-label="Approve AC-BIL-9303"]';
const FIELD = 'form input[name="item"]';
const ADD = 'form button';
const LOGIN_BACK_LINE = 'Nothing was written. Your login is live again: try again.';
const STOPPED = ok({ ...WRITTEN_CHANGE, status: 'stopped' });
const BUSY: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'busy', detail: 'x' } };

function taskWith(checklist: readonly ChecklistRow[], status = 'in_progress'): ScriptedReply {
  return ok(reply('task', {}, { id: FEATURE.feature_id, module: FEATURE.module, status, checklist: [...checklist] } satisfies Partial<RecordReply>));
}

async function openTask(task: ScriptedReply, session = UNLOCKED, change = ok(WRITTEN_CHANGE)) {
  const replies: Record<string, ScriptedReply> = { 'GET /api/access': WRITES_ON, 'GET /api/owner/session': session, [TASK_READ]: task, [CHANGES]: change };
  const sent = scriptApi(replies);
  const { global, queryClient } = await screenSetup('/tasks/BIL-9201', OWNER_PLACE);
  const page = mount(RecordScreen, { props: { collection: 'tasks', id: 'BIL-9201' }, global, attachTo: document.body });
  // Only once the login is read does a page with no button say anything.
  await vi.waitFor(() => expect([queryClient.getQueryState(OWNER_SESSION_KEY)?.status, page.find('h1').exists()]).toEqual(['success', true]));
  await flushPromises();
  return { page, sent, replies, queryClient };
}

/** Each row's state and approval words. */
function shownRows(page: VueWrapper): readonly (readonly string[])[] {
  return page.findAll('tbody tr').map((row) => [row.get('td').text(), row.get('td:nth-child(3) span').text()]);
}

function shownLine(page: VueWrapper): string {
  return page.get('p[aria-live="polite"]').text();
}

const BOTH_ROWS = [['pass', 'approved'], ['—', 'waiting for you']] as const;
const EVERY_BUTTON = ['Reject AC-BIL-9301', 'Approve AC-BIL-9303', 'Reject AC-BIL-9303', 'Add'];

test.each<[string, ScriptedReply, ScriptedReply, unknown]>([
  ['an unlocked page', taskWith([APPROVED, WAITING]), UNLOCKED, { heading: true, rows: BOTH_ROWS, buttons: EVERY_BUTTON }],
  ['a locked page', taskWith([APPROVED, WAITING]), LOCKED, { heading: true, rows: BOTH_ROWS, buttons: [] }],
  ['a done task', taskWith([APPROVED, WAITING], 'done'), UNLOCKED, { heading: true, rows: BOTH_ROWS, buttons: [] }],
  ['a retired task', taskWith([APPROVED, WAITING], 'retired'), UNLOCKED, { heading: true, rows: BOTH_ROWS, buttons: [] }],
  ['an unlocked page of a task with no items', taskWith([]), UNLOCKED, { heading: true, rows: [], buttons: ['Add'] }],
  ['a locked page of a task with no items', taskWith([]), LOCKED, { heading: false, rows: [], buttons: [] }],
])('checklist__when_shown_on_%s__then_the_list_is_the_same_and_only_the_owner_who_may_write_gets_buttons', async (_case, task, session, shown) => {
  const { page } = await openTask(task, session);

  const buttons = page.findAll('tbody button, form button').map((button) => button.attributes('aria-label') ?? button.text());
  expect({ heading: page.text().includes('Checklist'), rows: shownRows(page), buttons }).toEqual(shown);
});

test.each<[string, string, object, readonly ChecklistRow[], string]>([
  ['Approve', APPROVE_WAITING, { kind: 'approve', item_id: 'AC-BIL-9303', tag: 't12345678' }, [APPROVED, { ...WAITING, state: 'missing' }],
    'AC-BIL-9303 is approved.'],
  ['Reject', REJECT_APPROVED, { kind: 'reject', item_id: 'AC-BIL-9301', tag: 't1f0c9a7e' }, [WAITING], 'AC-BIL-9301 left the checklist.'],
  ['Add', ADD, { kind: 'add', text: 'Paper copies are kept' }, [APPROVED, ADDED, WAITING], 'The new item is on the checklist.'],
])('checklist__when_%s_is_pressed__then_one_change_is_posted_and_the_page_shows_the_next_read', async (_case, button, fields, next, line) => {
  const { page, sent, replies, queryClient } = await openTask(taskWith([APPROVED, WAITING]));
  queryClient.setQueryData(waitingResource({}).key, { items: [] });
  await page.get(FIELD).setValue('  Paper\tcopies\u0001 are kept ');
  const nextRead = heldReply(taskWith(next));
  replies[TASK_READ] = nextRead.reply;
  replies['GET /api/settings'] = heldReply(ok({})).reply;  // a read the click must not wait for

  await page.get(button).trigger('click');
  await vi.waitFor(() => expect(sentTo(sent, TASK_READ)).toHaveLength(2));
  await flushPromises();
  expect(shownLine(page)).toBe('');  // nothing is said over the list as it was before the click
  nextRead.release();
  await vi.waitFor(() => expect([shownLine(page), shownRows(page)])
    .toEqual([line, next.map((row) => (row.state === null ? ['—', 'waiting for you'] : [row.state, 'approved']))]));

  expect(sent.filter((call) => call.route.startsWith('POST'))).toEqual([{ route: CHANGES, body: { ...fields, ...FEATURE, csrf: CSRF }, params: undefined }]);
  expect(page.get<HTMLInputElement>(FIELD).element.value === '').toBe(button === ADD);
  expect(queryClient.getQueryState(waitingResource({}).key)?.isInvalidated).toBe(true);  // the top bar's count is read again
});

test('checklist__when_a_second_item_is_typed_after_a_written_add__then_the_first_one_s_line_is_not_said_over_it', async () => {
  const { page } = await openTask(taskWith([APPROVED]));
  await page.get(FIELD).setValue('Paper copies are kept');
  await page.get(ADD).trigger('click');
  await vi.waitFor(() => expect(shownLine(page)).toBe('The new item is on the checklist.'));

  await page.get(FIELD).setValue('Old numbers stay');

  expect(shownLine(page)).toBe('');
});

test('checklist__when_another_task_is_opened__then_the_item_typed_for_the_first_is_not_in_its_field', async () => {
  const { page, replies } = await openTask(taskWith([APPROVED]));
  await page.get(FIELD).setValue('Paper copies are kept');
  replies[TASK_READ] = ok(reply('task', {}, { id: 'BIL-9202', module: FEATURE.module, status: 'in_progress', checklist: [WAITING] }));

  await page.setProps({ id: 'BIL-9202' });
  await vi.waitFor(() => expect(page.find(APPROVE_WAITING).exists()).toBe(true));

  expect(page.get<HTMLInputElement>(FIELD).element.value).toBe('');
});

test('checklist__when_buttons_are_pressed_while_a_click_runs__then_no_second_change_is_posted', async () => {
  const held = heldReply(ok(WRITTEN_CHANGE));
  const { page, sent } = await openTask(taskWith([APPROVED, WAITING]), UNLOCKED, held.reply);
  await page.get(FIELD).setValue('Paper copies are kept');

  for (const button of [APPROVE_WAITING, APPROVE_WAITING, REJECT_APPROVED, ADD]) await page.get(button).trigger('click');
  const { readonly, disabled } = page.get(FIELD).attributes();
  expect([readonly, disabled]).toEqual(['', undefined]);  // a disabled field would lose the keyboard focus
  held.release();
  await flushPromises();

  expect(sentTo(sent, CHANGES)).toHaveLength(1);
});

test.each<[string, ScriptedReply, string]>([
  ['refused', BUSY, 'Try again'],
  ['refused for a login newer than the page', refusedFor(403, 'csrf'), LOGIN_BACK_LINE],
  ['stopped half-way', STOPPED, 'may have been written'],
])('checklist__when_an_add_is_%s__then_the_typed_text_stays_and_the_page_says_so', async (_case, answer, said) => {
  const { page } = await openTask(taskWith([APPROVED]), UNLOCKED, answer);
  await page.get(FIELD).setValue('Paper copies are kept');

  await page.get(ADD).trigger('click');
  await vi.waitFor(() => expect(shownLine(page)).toContain(said));

  expect(page.get<HTMLInputElement>(FIELD).element.value).toBe('Paper copies are kept');
});

test('checklist__when_the_login_ends_on_an_add__then_the_typed_text_stays_and_add_is_held_until_the_owner_unlocks_again', async () => {
  const { page, replies, queryClient } = await openTask(taskWith([]), UNLOCKED, refusedFor(403, 'session'));
  await page.get(FIELD).setValue('Paper copies are kept');
  replies['GET /api/owner/session'] = LOCKED;

  await page.get(ADD).trigger('click');

  await vi.waitFor(() => expect([shownLine(page).includes('Unlock again'), page.get<HTMLInputElement>(FIELD).element.value,
    page.get(ADD).attributes('disabled')]).toEqual([true, 'Paper copies are kept', '']));

  replies['GET /api/owner/session'] = UNLOCKED;
  await queryClient.invalidateQueries({ queryKey: OWNER_SESSION_KEY });

  await vi.waitFor(() => expect([shownLine(page), page.get<HTMLInputElement>(FIELD).element.value,
    page.get(ADD).attributes('disabled')]).toEqual([LOGIN_BACK_LINE, 'Paper copies are kept', undefined]));
});

test('checklist__when_a_click_settles_while_the_typed_item_is_too_long__then_the_page_says_both', async () => {
  const { page } = await openTask(taskWith([WAITING]), UNLOCKED, STOPPED);
  await page.get(FIELD).setValue('a'.repeat(2001));

  await page.get(APPROVE_WAITING).trigger('click');
  await vi.waitFor(() => expect(shownLine(page)).toContain('may have been written'));

  expect(shownLine(page)).toContain('too long to send');
});

// For BIL-9201 the form takes 119 bytes besides the text and a Cyrillic letter takes 6, so 1345 of them and 3 Latin letters make 8192.
test.each<[string, string, boolean]>([
  ['a form of 8192 bytes', `${'я'.repeat(1345)}abc`, false],
  ['a form of 8193 bytes', `${'я'.repeat(1345)}abcd`, true],
])('checklist__when_the_new_item_makes_%s__then_only_one_past_a_limit_is_held_whole_and_the_page_says_so', async (_case, text, tooLong) => {
  const { page } = await openTask(taskWith([APPROVED]));

  await page.get(FIELD).setValue(text);

  expect({ held: page.get(ADD).attributes('disabled') !== undefined, said: shownLine(page).includes('too long to send'),
    whole: page.get<HTMLInputElement>(FIELD).element.value === text }).toEqual({ held: tooLong, said: tooLong, whole: true });
});
