// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { readChosen } from '../lists/listAddress';
import { reply } from '../record/replyFixtures';
import { BOARD_ADDRESS, boardToolbar, columnsOf, iterationsOf, switchedRetired, type BoardChosen } from './boardView';

function task(id: string, status: string, iteration?: unknown): RecordReply {
  return reply('task', iteration === undefined ? {} : { iteration }, { id, status });
}

test.each<[string, readonly RecordReply[], readonly (readonly [string, readonly string[]])[]]>([
  ['mixed statuses and one cancelled', [task('BIL-903', 'blocked'), task('BIL-901', 'pending'), task('BIL-905', 'cancelled'),
    task('BIL-907', 'blocked'), task('BIL-904', 'done'), task('BIL-902', 'in_progress')],
  [['pending', ['BIL-901']], ['in_progress', ['BIL-902']], ['blocked', ['BIL-903', 'BIL-907']], ['done', ['BIL-904']]]],
  ['only blocked tasks', [task('BIL-907', 'blocked'), task('BIL-903', 'blocked')],
    [['pending', []], ['in_progress', []], ['blocked', ['BIL-907', 'BIL-903']], ['done', []]]],
])('columnsOf__when_the_reply_holds_%s__then_each_task_sits_in_its_status_column_in_the_order_sent', (_case, tasks, columns) => {
  expect(columnsOf(tasks).map((column) => [column.status, column.tasks.map((shown) => shown.id)])).toEqual(columns);
});

test.each<[string, readonly RecordReply[], readonly string[]]>([
  ['the retired switch off', [task('BIL-904', 'done', 'I2'), task('BIL-901', 'pending', 'I1'), task('BIL-902', 'in_progress', 'I1')], ['I1', 'I2']],
  ['the retired switch on', [task('BIL-906', 'done', 'retired'), task('BIL-901', 'pending', 'I1')], ['I1', 'retired']],
  ['a task with no iteration and one written as a number', [task('BIL-908', 'blocked'), task('BIL-907', 'blocked', 3),
    task('BIL-901', 'pending', 'I1')], ['3', 'I1']],
])('iterationsOf__when_the_tasks_let_through_are_those_of_%s__then_the_chips_are_their_sorted_iterations', (_case, tasks, chips) => {
  expect(iterationsOf(tasks)).toEqual(chips);
});

test.each<[string, BoardChosen, BoardChosen]>([
  ['the retired iteration chosen', { status: '', iteration: 'retired', retired: true, sort: 'priority', label: '' },
    { status: '', iteration: '', retired: false, sort: 'priority', label: '' }],
  ['another iteration chosen', { status: 'done', iteration: 'I1', retired: true, sort: 'id', label: '' },
    { status: 'done', iteration: 'I1', retired: false, sort: 'id', label: '' }],
])('switchedRetired__when_turned_off_with_%s__then_only_a_retired_iteration_is_dropped', (_case, chosen, switched) => {
  expect(switchedRetired(chosen)).toEqual(switched);
});

test('boardToolbar__when_the_default_choice_is_shown__then_its_chips_that_keep_the_default_link_to_the_bare_board', () => {
  const rows = boardToolbar('billing', readChosen({}, BOARD_ADDRESS), [task('BIL-901', 'pending', 'I1')], undefined);
  const hrefOf = (label: string, text: string): string | undefined => rows.find((row) => row.label === label)?.chips.find((chip) => chip.text === text)?.href;
  expect([hrefOf('Iteration', 'all'), hrefOf('Status', 'all'), hrefOf('Sort', 'priority')]).toEqual(['/modules/billing/board', '/modules/billing/board', '/modules/billing/board']);
  expect(hrefOf('Iteration', 'I1')).toBe('/modules/billing/board?iteration=I1');
});
