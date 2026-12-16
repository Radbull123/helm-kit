// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { readChosen, SWITCH_ON } from '../lists/listAddress';
import { reply } from '../record/replyFixtures';
import { BOARD_ADDRESS, boardToolbar, columnsOf, iterationsOf, readBoardChosen, switchedRetired, type BoardChosen } from './boardView';

function task(id: string, status: string, iteration?: unknown): RecordReply {
  return reply('task', iteration === undefined ? {} : { iteration }, { id, status });
}

test.each<[string, readonly RecordReply[], boolean, readonly (readonly [string, readonly string[]])[]]>([
  ['mixed statuses and one cancelled', [task('BIL-903', 'blocked'), task('BIL-901', 'pending'), task('BIL-905', 'cancelled'),
    task('BIL-907', 'blocked'), task('BIL-904', 'done'), task('BIL-902', 'in_progress')], false,
  [['pending', ['BIL-901']], ['in_progress', ['BIL-902']], ['blocked', ['BIL-903', 'BIL-907']], ['done', ['BIL-904']]]],
  ['only blocked tasks', [task('BIL-907', 'blocked'), task('BIL-903', 'blocked')], false,
    [['pending', []], ['in_progress', []], ['blocked', ['BIL-907', 'BIL-903']], ['done', []]]],
  ['a retired task and the switch on', [task('BIL-906', 'retired'), task('BIL-904', 'done')], true,
    [['pending', []], ['in_progress', []], ['blocked', []], ['done', ['BIL-904']], ['retired', ['BIL-906']]]],
])('columnsOf__when_the_reply_holds_%s__then_each_shown_status_column_holds_its_tasks_in_the_order_sent', (_case, tasks, retired, columns) => {
  expect(columnsOf(tasks, retired).map((column) => [column.status, column.tasks.map((shown) => shown.id)])).toEqual(columns);
});

test.each<[string, readonly RecordReply[], readonly string[]]>([
  ['tasks in ordinary iterations', [task('BIL-904', 'done', 'I2'), task('BIL-901', 'pending', 'I1'), task('BIL-902', 'in_progress', 'I1')], ['I1', 'I2']],
  ['a task in an iteration named retired', [task('BIL-904', 'done', 'retired'), task('BIL-901', 'pending', 'I1')], ['I1', 'retired']],
  ['a task with no iteration and one written as a number', [task('BIL-908', 'blocked'), task('BIL-907', 'blocked', 3),
    task('BIL-901', 'pending', 'I1')], ['3', 'I1']],
])('iterationsOf__when_the_tasks_let_through_are_those_of_%s__then_the_chips_are_their_sorted_iterations', (_case, tasks, chips) => {
  expect(iterationsOf(tasks)).toEqual(chips);
});

test.each<[string, BoardChosen, BoardChosen]>([
  ['the retired status chosen', { status: 'retired', iteration: 'I1', retired: true, sort: 'priority', label: '' },
    { status: '', iteration: 'I1', retired: false, sort: 'priority', label: '' }],
  ['an iteration named retired chosen', { status: '', iteration: 'retired', retired: true, sort: 'priority', label: '' },
    { status: '', iteration: 'retired', retired: false, sort: 'priority', label: '' }],
  ['another status and iteration chosen', { status: 'done', iteration: 'I1', retired: true, sort: 'id', label: '' },
    { status: 'done', iteration: 'I1', retired: false, sort: 'id', label: '' }],
])('switchedRetired__when_turned_off_with_%s__then_only_a_chosen_retired_status_is_cleared', (_case, chosen, switched) => {
  expect(switchedRetired(chosen)).toEqual(switched);
});

test('boardToolbar__when_the_default_choice_is_shown__then_its_chips_that_keep_the_default_link_to_the_bare_board', () => {
  const rows = boardToolbar('billing', readChosen({}, BOARD_ADDRESS), [task('BIL-901', 'pending', 'I1')], undefined);
  const hrefOf = (label: string, text: string): string | undefined => rows.find((row) => row.label === label)?.chips.find((chip) => chip.text === text)?.href;
  expect([hrefOf('Iteration', 'all'), hrefOf('Status', 'all'), hrefOf('Sort', 'priority')]).toEqual(['/modules/billing/board', '/modules/billing/board', '/modules/billing/board']);
  expect(hrefOf('Iteration', 'I1')).toBe('/modules/billing/board?iteration=I1');
});

test.each<[string, boolean, readonly string[]]>([
  ['off', false, ['all', 'pending', 'in progress', 'blocked', 'done']],
  ['on', true, ['all', 'pending', 'in progress', 'blocked', 'done', 'retired']],
])('boardToolbar__when_the_show_retired_switch_is_%s__then_the_status_row_offers_retired_only_when_it_is_on', (_case, retired, texts) => {
  const rows = boardToolbar('billing', readChosen(retired ? { retired: SWITCH_ON } : {}, BOARD_ADDRESS), undefined, undefined);
  expect(rows.find((row) => row.label === 'Status')?.chips.map((chip) => chip.text)).toEqual(texts);
});

test.each<[string, Record<string, string>, string]>([
  ['off', { status: 'retired' }, ''],
  ['on', { status: 'retired', retired: SWITCH_ON }, 'retired'],
])('readBoardChosen__when_the_address_names_the_retired_status_with_the_show_retired_switch_%s__then_the_status_counts_only_when_it_is_on', (_case, query, status) => {
  expect(readBoardChosen(query).status).toBe(status);
});

test('boardToolbar__when_the_chosen_iteration_is_held_only_by_retired_tasks_and_the_switch_is_off__then_the_iteration_row_still_offers_it_as_the_active_chip', () => {
  const rows = boardToolbar('billing', readChosen({ iteration: 'I9' }, BOARD_ADDRESS), [task('BIL-901', 'pending', 'I1')], undefined);
  const chips = rows.find((row) => row.label === 'Iteration')?.chips ?? [];
  expect(chips.map((chip) => [chip.text, chip.active])).toEqual([['all', false], ['I1', false], ['I9', true]]);
});
