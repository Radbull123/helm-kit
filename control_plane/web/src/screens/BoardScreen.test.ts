// A module's board as the owner uses it: who gets the status control and a draggable card, what a drop posts, and where the card
// stands once its move settles.
import { onlineManager } from '@tanstack/vue-query';
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { CollectionReply, MemoryReply } from '../api/resources';
import { buttonNamed, CSRF, heldReply, LOCKED, ok, OWNER_PLACE, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON, WRITTEN_CHANGE, type ScriptedReply } from '../owner/screenRuns';
import StatusControl from '../owner/StatusControl.vue';
import { reply } from '../record/replyFixtures';
import BoardScreen from './BoardScreen.vue';

enableAutoUnmount(afterEach);

const TASK_ID = 'BIL-9201';
const OTHER_TASK_ID = 'BIL-9202';
const TASKS_READ = 'GET /api/tasks';
const CHANGES = 'POST /api/owner/changes';
const MEMORY = ok({ name: 'helm-memory', modules: ['billing', 'invoicing'], loaded_at: '2026-12-17T09:00:00Z', reload_failure: null } satisfies MemoryReply);
const TO_DONE = { kind: 'status', module: 'billing', feature_id: TASK_ID, to: 'done', from_status: 'in_progress', csrf: CSRF };
const STALE: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli',
  detail: `${TASK_ID} is blocked`, refusal: 'stale', current_status: 'blocked' } };

const BUSY: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'busy',
  detail: `${TASK_ID} is being moved` } };

afterEach(() => {
  vi.restoreAllMocks();
  onlineManager.setOnline(true);
});

function tasksReply(ids: readonly string[], status: string): ScriptedReply {
  return ok({ items: ids.map((id) => reply('task', {}, { id, module: 'billing', status })) } satisfies CollectionReply);
}

function tasksAt(status: string): ScriptedReply {
  return tasksReply([TASK_ID], status);
}

async function mountBoard(session: ScriptedReply, change?: ScriptedReply, tasks = tasksAt('in_progress')) {
  const replies: Record<string, ScriptedReply> = { 'GET /api/memory': MEMORY, [TASKS_READ]: tasks, 'GET /api/access': WRITES_ON,
    'GET /api/owner/session': session, ...(change ? { [CHANGES]: change } : {}) };
  const sent = scriptApi(replies);
  const { global } = await screenSetup('/modules/billing/board', OWNER_PLACE);
  const wrapper = mount(BoardScreen, { props: { module: 'billing' }, global, attachTo: document.body });
  await flushPromises();
  return { wrapper, sent, replies };
}

function cardOf(wrapper: VueWrapper, taskId: string) {
  return wrapper.find(`article[aria-label="${taskId}"]`);
}

function columnOf(wrapper: VueWrapper): string | null | undefined {
  return cardOf(wrapper, TASK_ID).element.closest('section')?.getAttribute('aria-label');
}

async function dropOn(wrapper: VueWrapper, column: string, taskId = TASK_ID): Promise<void> {
  await cardOf(wrapper, taskId).trigger('dragstart');
  await wrapper.find(`section[aria-label="${column}"]`).trigger('dragover');
  await wrapper.find(`section[aria-label="${column}"]`).trigger('drop');
  await flushPromises();
}

test.each<[string, ScriptedReply, number]>([
  ['locked', LOCKED, 0],
  ['unlocked on the owner host', UNLOCKED, 1],
])('board__when_%s__then_only_the_unlocked_owner_gets_a_status_control_and_a_draggable_card', async (_case, session, offered) => {
  const { wrapper } = await mountBoard(session);

  expect({ controls: wrapper.findAll('button[aria-haspopup="dialog"]').length, draggable: wrapper.findAll('article[draggable="true"]').length })
    .toEqual({ controls: offered, draggable: offered });
});

test.each<[string, string, readonly unknown[]]>([
  ['another column', 'done', [TO_DONE]],
  ['its own column', 'in_progress', []],
])('board__when_a_card_is_dropped_on_%s__then_only_a_different_status_is_posted_and_the_card_stands_there_while_the_write_runs', async (_case, column, posted) => {
  const held = heldReply(ok(WRITTEN_CHANGE));
  const { wrapper, sent } = await mountBoard(UNLOCKED, held.reply);

  await dropOn(wrapper, column);

  const whileRunning = { posted: sentTo(sent, CHANGES), column: columnOf(wrapper), faded: cardOf(wrapper, TASK_ID).classes().includes('opacity-50') };
  held.release();
  await flushPromises();
  expect(whileRunning).toEqual({ posted, column, faded: posted.length > 0 });
});

test.each<[string, ScriptedReply, string, string]>([
  ['refused because the task had moved', STALE, 'blocked', 'is now blocked'],
  ['stopped', ok({ ...WRITTEN_CHANGE, status: 'stopped' }), 'pending', 'may have landed'],
])('board__when_a_move_is_%s__then_the_card_stands_where_memory_now_holds_it_and_the_alert_says_why', async (_case, answer, memoryStatus, carries) => {
  const held = heldReply(answer);
  const { wrapper, replies } = await mountBoard(UNLOCKED, held.reply);
  await dropOn(wrapper, 'done');

  replies[TASKS_READ] = tasksAt(memoryStatus);  // what memory holds once the CLI has run
  held.release();
  await flushPromises();

  expect({ column: columnOf(wrapper), said: wrapper.find('[role="alert"]').text().includes(carries), polite: wrapper.find('[aria-live="polite"]').text() })
    .toEqual({ column: memoryStatus, said: true, polite: '' });
});

test('board__when_the_browser_reports_offline__then_a_drop_is_posted_at_once_and_the_card_stands_where_memory_holds_it', async () => {
  const { wrapper, sent, replies } = await mountBoard(UNLOCKED, STALE);
  replies[TASKS_READ] = tasksAt('blocked');
  window.dispatchEvent(new Event('offline'));

  await dropOn(wrapper, 'done');

  expect({ posted: sentTo(sent, CHANGES), column: columnOf(wrapper) }).toEqual({ posted: [TO_DONE], column: 'blocked' });
});

test('board__when_another_card_moves_after_a_refusal__then_the_refusal_stays_shown_and_its_card_may_move_again', async () => {
  const { wrapper, replies } = await mountBoard(UNLOCKED, STALE, tasksReply([TASK_ID, OTHER_TASK_ID], 'in_progress'));
  await dropOn(wrapper, 'done');
  const otherMove = heldReply(ok(WRITTEN_CHANGE));
  replies[CHANGES] = otherMove.reply;

  await dropOn(wrapper, 'done', OTHER_TASK_ID);
  const refusedCardDraggable = cardOf(wrapper, TASK_ID).attributes('draggable');
  otherMove.release();
  await flushPromises();

  expect({ refusedCardDraggable, alerts: wrapper.findAll('[role="alert"]').map((alert) => alert.text().includes(`${TASK_ID} is now blocked`)),
    announced: wrapper.find('[aria-live="polite"]').text() })
    .toEqual({ refusedCardDraggable: 'true', alerts: [true], announced: `${OTHER_TASK_ID} moved from in progress to done.` });
});

test('board__when_a_status_is_chosen_on_the_card_control__then_that_status_is_posted', async () => {
  const { wrapper, sent } = await mountBoard(UNLOCKED, ok(WRITTEN_CHANGE));

  await wrapper.find('button[aria-haspopup="dialog"]').trigger('click');
  await buttonNamed(wrapper, 'done').trigger('click');
  await flushPromises();

  expect(sentTo(sent, CHANGES)).toEqual([TO_DONE]);
});

test('board__when_a_card_whose_move_runs_is_dragged_or_chosen_again__then_no_second_move_is_posted', async () => {
  const held = heldReply(ok(WRITTEN_CHANGE));
  const { wrapper, sent } = await mountBoard(UNLOCKED, held.reply);
  await dropOn(wrapper, 'done');

  await dropOn(wrapper, 'blocked');
  wrapper.findComponent(StatusControl).vm.$emit('choose', 'blocked');  // the control is aria-disabled while the move runs, so its panel cannot open
  await flushPromises();
  held.release();
  await flushPromises();

  expect(sentTo(sent, CHANGES)).toEqual([TO_DONE]);
});

test('board__when_locked_and_a_drag_starts_on_the_card_id_link__then_no_column_lights_and_no_card_fades', async () => {
  const { wrapper } = await mountBoard(LOCKED);
  const link = wrapper.find(`article[aria-label="${TASK_ID}"] a`);
  const dragStart = new Event('dragstart', { bubbles: true, cancelable: true });

  link.element.dispatchEvent(dragStart);
  await wrapper.find('section[aria-label="done"]').trigger('dragover');

  expect({
    link: link.exists(),
    lit: wrapper.find('section[aria-label="done"]').classes().includes('outline-dashed'),
    faded: wrapper.find(`article[aria-label="${TASK_ID}"]`).classes().includes('opacity-50'),
    prevented: dragStart.defaultPrevented,
  }).toEqual({ link: true, lit: false, faded: false, prevented: false });
});

test('board__when_a_status_is_chosen_on_the_card_control_and_refused__then_focus_returns_to_that_cards_control_in_its_column', async () => {
  const held = heldReply(STALE);
  const { wrapper } = await mountBoard(UNLOCKED, held.reply);

  await wrapper.find('button[aria-haspopup="dialog"]').trigger('click');
  await buttonNamed(wrapper, 'done').trigger('click');
  await flushPromises();
  held.release();
  await flushPromises();

  expect(document.activeElement).toBe(wrapper.find(`section[aria-label="in_progress"] button[aria-label^="Change status of ${TASK_ID}"]`).element);
});

test('board__when_a_move_is_refused_busy_and_the_module_changes__then_its_alert_is_not_shown_on_the_other_board', async () => {
  const { wrapper } = await mountBoard(UNLOCKED, BUSY);
  await wrapper.find('button[aria-haspopup="dialog"]').trigger('click');
  await buttonNamed(wrapper, 'done').trigger('click');
  await flushPromises();
  const alertedHere = wrapper.find('[role="alert"]').exists();

  await wrapper.setProps({ module: 'invoicing' });
  await flushPromises();

  expect({ here: alertedHere, there: wrapper.find('[role="alert"]').exists() }).toEqual({ here: true, there: false });
});
