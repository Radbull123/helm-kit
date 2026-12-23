// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from './replyFixtures';
import { optionRows, pickOf, splitPick } from './teamPick';

test.each<[string, RecordReply, string | undefined]>([
  ['an escalation', reply('escalation', {}, { sections: [{ name: 'Recommendation', text: 'Use the reserve.' }] }), 'Use the reserve.'],
  ['a question whose file has no such section', reply('question', {}), ''],
  ['a decision that waits for review', reply('decision', {}, { status: 'pending-review', sections: [{ name: 'Decision', text: 'Archive yearly.' }] }), 'Archive yearly.'],
  ['a decision in force', reply('decision', {}, { status: 'active', sections: [{ name: 'Decision', text: 'Archive yearly.' }] }), undefined],
  ['a task', reply('task', {}), undefined],
])('pickOf__when_the_record_is_%s__then_only_one_that_asks_gives_the_text_its_kind_s_writer_puts_the_pick_in', (_case, record, text) => {
  expect(pickOf(record)?.text).toBe(text);
});

const NEAR_MISSES = ['* Paper => none', '- Stamps -> none', '  - Copies => two', '- Seals =>', '1. Ink => black'].join('\n');
const CONDITIONS = 'Only if the bank agrees:\n- Pay now => yes\nIf it does not:\n- Pay now => no';
const COMMENTED_POINT = '- Sending => by email <!--\n- Delete old files => yes\n-->';

test.each<[string, string, ReturnType<typeof splitPick>]>([
  ['points, then prose', '- Sending => by email\n- Signing => the desk => by hand\n\nThe post takes a week.',
    { points: [{ decided: 'Sending', pick: 'by email' }, { decided: 'Signing', pick: 'the desk => by hand' }], rest: 'The post takes a week.' }],
  ['prose alone', 'Send them by email.\nThe post takes a week.', { points: [], rest: 'Send them by email.\nThe post takes a week.' }],
  ['lines that nearly are points', NEAR_MISSES, { points: [], rest: NEAR_MISSES }],
  ['points under conditions', CONDITIONS, { points: [], rest: CONDITIONS }],
  ['a commented-out point after a point', '- Sending => by email\n<!--\n- Delete old files => yes\n-->',
    { points: [{ decided: 'Sending', pick: 'by email' }], rest: '<!--\n- Delete old files => yes\n-->' }],
  ['a comment opened on a point line', COMMENTED_POINT, { points: [], rest: COMMENTED_POINT }],
  ['nothing', '', null],
  ['a bare none', ' None. ', null],
])('splitPick__when_the_team_s_text_is_%s__then_only_the_points_it_starts_with_are_rows_and_the_rest_is_as_written', (_case, text, split) => {
  expect(splitPick(text)).toEqual(split);
});

const COMMENTED_OPTIONS = '- A. Post it.\n<!--\n- C. Do nothing.\n-->\n- B. Email it.';

test.each<[string, string, readonly string[]]>([
  ['a list, one option on two lines', '- A. Post it.\n  It takes a week.\n- B. Email it.', ['A. Post it.\n  It takes a week.', 'B. Email it.']],
  ['a sentence', 'Send it by post, or by courier.', ['Send it by post, or by courier.']],
  ['a list with a commented-out option', COMMENTED_OPTIONS, [COMMENTED_OPTIONS]],
])('optionRows__when_the_options_are_%s__then_each_is_one_row_without_its_mark_unless_a_comment_would_be_torn', (_case, text, rows) => {
  expect(optionRows(text)).toEqual(rows);
});
