// @vitest-environment node
import { expect, test } from 'vitest';
import type { StatusMove } from '../api/owner';
import { reply } from '../record/replyFixtures';
import { mayMove, placedTasks } from './boardMoves';

const PENDING_TASK = reply('task', {}, { id: 'BIL-9201', status: 'pending' });
const BLOCKED_TASK = reply('task', {}, { id: 'BIL-9202', status: 'blocked' });
const FIRST_TO_DONE: StatusMove = { module: 'billing', feature_id: 'BIL-9201', from_status: 'pending', to: 'done' };
const SECOND_TO_RETIRED: StatusMove = { module: 'billing', feature_id: 'BIL-9202', from_status: 'blocked', to: 'retired' };

test.each<[string, readonly StatusMove[], readonly (string | null)[]]>([
  ['no move runs', [], ['pending', 'blocked']],
  ['one card moves', [FIRST_TO_DONE], ['done', 'blocked']],
  ['two cards move at once', [FIRST_TO_DONE, SECOND_TO_RETIRED], ['done', 'retired']],
])('placedTasks__when_%s__then_each_card_shows_where_its_running_move_asks_else_where_memory_holds_it', (_case, running, statuses) => {
  expect(placedTasks([PENDING_TASK, BLOCKED_TASK], running).map((task) => task.status)).toEqual(statuses);
});

const SECOND_PENDING_TASK = reply('task', {}, { id: 'BIL-9202', status: 'pending' });
const SECOND_PENDING_TO_DONE: StatusMove = { module: 'billing', feature_id: 'BIL-9202', from_status: 'pending', to: 'done' };

test('placedTasks__when_only_the_second_of_two_pending_cards_moves__then_only_that_card_shows_the_new_status', () => {
  expect(placedTasks([PENDING_TASK, SECOND_PENDING_TASK], [SECOND_PENDING_TO_DONE]).map((task) => task.status)).toEqual(['pending', 'done']);
});

test.each<[string, readonly StatusMove[], boolean]>([
  ['its own move runs', [FIRST_TO_DONE], false],
  ['only another card moves', [SECOND_TO_RETIRED], true],
])('mayMove__when_%s__then_the_card_may_start_a_move_only_while_none_of_its_own_runs', (_case, running, allowed) => {
  expect(mayMove('BIL-9201', running)).toBe(allowed);
});
