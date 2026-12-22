// A task's status on its page, as the record page and a side panel hold it: what the owner may do there, what it posts, what it says.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { type RecordSummary, waitingResource } from '../api/resources';
import Pill from '../components/Pill.vue';
import { reply } from '../record/replyFixtures';
import type { PagePlace } from './ownerOrigin';
import { buttonNamed, CSRF, heldReply, LOCKED, LOOPBACK_PLACE, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_OFF, WRITES_ON,
  WRITTEN_CHANGE, type ScriptedReply } from './screenRuns';
import StatusControl from './StatusControl.vue';
import TaskStatus from './TaskStatus.vue';

enableAutoUnmount(afterEach);

const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const CHANGES = 'POST /api/owner/changes';
const TASK = reply('task', {}, { id: 'BIL-9201', module: 'billing', status: 'in_progress' });
const UNLOCKED_OWNER = { [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [CHANGES]: ok(WRITTEN_CHANGE) };
const BUSY: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'busy', detail: 'x' } };
const BUSY_WORDS = 'Try again';

afterEach(() => {
  vi.restoreAllMocks();
});

async function mountStatus(task: RecordSummary, replies: Readonly<Record<string, ScriptedReply>>, place: PagePlace = OWNER_PLACE) {
  const sent = scriptApi(replies);
  const { global, queryClient } = await screenSetup(`/tasks/${task.id}`, place);
  const wrapper = mount(TaskStatus, { props: { task }, global, attachTo: document.body });
  await flushPromises();
  return { wrapper, sent, queryClient };
}

async function chooseDone(wrapper: VueWrapper): Promise<void> {
  await wrapper.find('button[aria-haspopup="dialog"]').trigger('click');
  await buttonNamed(wrapper, 'done').trigger('click');
  await flushPromises();
}

test('taskStatus__when_unlocked_and_a_status_is_chosen__then_one_change_is_posted_from_the_status_shown', async () => {
  const { wrapper, sent } = await mountStatus(TASK, UNLOCKED_OWNER);

  await chooseDone(wrapper);

  expect(sentTo(sent, CHANGES)).toEqual([{ kind: 'status', module: 'billing', feature_id: 'BIL-9201', to: 'done', from_status: 'in_progress', csrf: CSRF }]);
  expect(sent.map((call) => call.route).filter((route) => route.startsWith('POST'))).toEqual([CHANGES]);
});

test('taskStatus__when_a_move_is_written__then_the_live_region_names_the_old_and_the_new_status', async () => {
  const { wrapper } = await mountStatus(TASK, UNLOCKED_OWNER);

  await chooseDone(wrapper);

  expect({ polite: wrapper.find('[aria-live="polite"]').text(), alert: wrapper.find('[role="alert"]').exists() })
    .toEqual({ polite: 'BIL-9201 moved from in progress to done.', alert: false });
});

test('taskStatus__when_a_move_settles__then_waiting_for_you_is_read_again', async () => {
  const { wrapper, queryClient } = await mountStatus(TASK, UNLOCKED_OWNER);
  const waitingKey = waitingResource({}).key;
  queryClient.setQueryData(waitingKey, { items: [] });

  await chooseDone(wrapper);

  expect(queryClient.getQueryState(waitingKey)?.isInvalidated).toBe(true);
});

test('taskStatus__when_a_move_is_still_running_and_the_task_changes__then_its_outcome_is_not_shown_on_the_other_task', async () => {
  const held = heldReply(BUSY);
  const { wrapper } = await mountStatus(TASK, { ...UNLOCKED_OWNER, [CHANGES]: held.reply });
  await chooseDone(wrapper);

  await wrapper.setProps({ task: { ...TASK, id: 'BIL-9202' } });
  held.release();
  await flushPromises();

  expect(wrapper.find('[role="alert"]').exists()).toBe(false);
});

test('taskStatus__when_a_move_is_refused__then_its_line_goes_to_the_alert_alone', async () => {
  const { wrapper } = await mountStatus(TASK, { ...UNLOCKED_OWNER, [CHANGES]: BUSY });

  await chooseDone(wrapper);

  expect(wrapper.find('[aria-live="polite"]').text()).toBe('');
  expect(wrapper.find('[role="alert"]').text()).toContain(BUSY_WORDS);
});

test('taskStatus__when_two_moves_are_refused_busy_in_a_row__then_the_second_is_announced_once_it_settles', async () => {
  const replies: Record<string, ScriptedReply> = { ...UNLOCKED_OWNER, [CHANGES]: BUSY };
  const { wrapper } = await mountStatus(TASK, replies);
  await chooseDone(wrapper);
  const secondMove = heldReply(BUSY);
  replies[CHANGES] = secondMove.reply;

  await chooseDone(wrapper);
  const alertWhileRunning = wrapper.find('[role="alert"]').exists();
  secondMove.release();
  await flushPromises();

  expect(alertWhileRunning).toBe(false);
  expect(wrapper.find('[role="alert"]').text()).toContain(BUSY_WORDS);
});

test('taskStatus__when_a_status_is_chosen_while_a_move_runs__then_no_second_move_is_posted', async () => {
  const held = heldReply(ok(WRITTEN_CHANGE));
  const { wrapper, sent } = await mountStatus(TASK, { ...UNLOCKED_OWNER, [CHANGES]: held.reply });
  await chooseDone(wrapper);

  await wrapper.find('button[aria-haspopup="dialog"]').trigger('click');
  const panelOpened = wrapper.find('[role="dialog"]').exists();
  wrapper.findComponent(StatusControl).vm.$emit('choose', 'blocked');  // the panel cannot open while the move runs
  await flushPromises();
  held.release();
  await flushPromises();

  expect({ panelOpened, moves: sentTo(sent, CHANGES).length }).toEqual({ panelOpened: false, moves: 1 });
});

test('taskStatus__when_a_move_is_refused_because_the_login_ended__then_no_control_is_left', async () => {
  const replies: Record<string, ScriptedReply> = { ...UNLOCKED_OWNER, [CHANGES]: refusedFor(403, 'session') };
  const { wrapper } = await mountStatus(TASK, replies);
  replies[SESSION_READ] = LOCKED;

  await chooseDone(wrapper);

  expect(wrapper.find('button[aria-haspopup="dialog"]').exists()).toBe(false);
});

test.each<[string, ScriptedReply, ScriptedReply, PagePlace, string, string]>([
  ['locked', WRITES_ON, LOCKED, OWNER_PLACE, 'in_progress', 'in progress'],
  ['with owner writes off', WRITES_OFF, UNLOCKED, OWNER_PLACE, 'in_progress', 'in progress'],
  ['off the owner host', WRITES_ON, UNLOCKED, LOOPBACK_PLACE, 'in_progress', 'in progress'],
  ['unlocked on a status no change takes', WRITES_ON, UNLOCKED, OWNER_PLACE, 'archived', 'archived'],
])('taskStatus__when_%s__then_it_shows_the_plain_status_and_no_control', async (_case, access, session, place, status, shown) => {
  const { wrapper } = await mountStatus({ ...TASK, status }, { [ACCESS_READ]: access, [SESSION_READ]: session }, place);

  expect({ controls: wrapper.findAll('button[aria-haspopup="dialog"]').length, pill: wrapper.findComponent(Pill).text() })
    .toEqual({ controls: 0, pill: shown });
});
