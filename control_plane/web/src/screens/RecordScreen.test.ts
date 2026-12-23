// The task page as the owner meets it: a status changed in place, and a refusal that finds the task moved on, so the page reads it again.
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { ThreadPage } from '../api/resources';
import { buttonNamed, ok, OWNER_PLACE, screenSetup, scriptApi, UNLOCKED, WRITES_ON, type ScriptedReply } from '../owner/screenRuns';
import { reply } from '../record/replyFixtures';
import RecordScreen from './RecordScreen.vue';

enableAutoUnmount(afterEach);

const TASK_READ = 'GET /api/tasks/{record_id}';
const CHANGES = 'POST /api/owner/changes';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const NO_THREAD = ok({ total: 0, entries: [], older: null } satisfies ThreadPage);
const TRIGGER = 'button[aria-haspopup="dialog"]';
const IN_PROGRESS = reply('task', {}, { id: 'BIL-9201', module: 'billing', status: 'in_progress' });
const BLOCKED = reply('task', {}, { id: 'BIL-9201', module: 'billing', status: 'blocked' });
const STALE: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'stale',
  current_status: 'blocked', detail: 'x' } };

afterEach(() => {
  vi.restoreAllMocks();
});

test('recordScreen__when_a_stale_move_settles__then_the_task_is_read_again', async () => {
  const replies: Record<string, ScriptedReply> = {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': UNLOCKED, [TASK_READ]: ok(IN_PROGRESS), [CHANGES]: STALE, [THREAD_READ]: NO_THREAD,
  };
  scriptApi(replies);
  const { global } = await screenSetup('/tasks/BIL-9201', OWNER_PLACE);
  const screen = mount(RecordScreen, { props: { collection: 'tasks', id: 'BIL-9201' }, global, attachTo: document.body });
  await vi.waitFor(() => expect(screen.find(TRIGGER).exists()).toBe(true));
  replies[TASK_READ] = ok(BLOCKED);  // the task moved on: the page's next read finds it blocked

  await screen.find(TRIGGER).trigger('click');
  await buttonNamed(screen, 'done').trigger('click');
  await flushPromises();

  await vi.waitFor(() => expect(screen.find(TRIGGER).text()).toContain('blocked'));
});
