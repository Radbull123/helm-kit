// @vitest-environment node
import { expect, test } from 'vitest';
import type { StatusMove } from '../api/owner';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { placedTasks } from './boardMoves';

const PENDING_TASK = reply('task', {}, { id: 'BIL-9201', status: 'pending' });
const BLOCKED_TASK = reply('task', {}, { id: 'BIL-9202', status: 'blocked' });
const FIRST_TO_DONE: StatusMove = { module: 'billing', feature_id: 'BIL-9201', from_status: 'pending', to: 'done' };
const SECOND_TO_RETIRED: StatusMove = { module: 'billing', feature_id: 'BIL-9202', from_status: 'blocked', to: 'retired' };

const SECOND_PENDING_TASK = reply('task', {}, { id: 'BIL-9202', status: 'pending' });
const SECOND_PENDING_TO_DONE: StatusMove = { module: 'billing', feature_id: 'BIL-9202', from_status: 'pending', to: 'done' };

test.each<[string, readonly RecordReply[], readonly StatusMove[], readonly (string | null)[]]>([
  ['two cards move at once', [PENDING_TASK, BLOCKED_TASK], [FIRST_TO_DONE, SECOND_TO_RETIRED], ['done', 'retired']],
  ['only the second of two pending cards moves', [PENDING_TASK, SECOND_PENDING_TASK], [SECOND_PENDING_TO_DONE], ['pending', 'done']],
])('placedTasks__when_%s__then_each_card_shows_where_its_running_move_asks_else_where_memory_holds_it', (_case, tasks, running, statuses) => {
  expect(placedTasks(tasks, running).map((task) => task.status)).toEqual(statuses);
});
