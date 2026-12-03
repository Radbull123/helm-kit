// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { shownRows } from './decisionsView';

const FIRST_NUMBER = 9000;

function decisions(count: number): readonly RecordReply[] {
  return Array.from({ length: count }, (_, position) => reply('decision', {}, { id: `D-L-${FIRST_NUMBER + position}` }));
}

test.each<[string, number, boolean, number, string]>([
  ['199 matched', 199, false, 199, 'D-L-9198'],
  ['200 matched', 200, false, 200, 'D-L-9199'],
  ['201 matched', 201, false, 200, 'D-L-9199'],
  ['201 matched and all asked for', 201, true, 201, 'D-L-9200'],
])('shownRows__when_%s__then_the_first_200_are_shown_unless_all_are_asked_for', (_case, matched, showAll, count, last) => {
  const shown = shownRows(decisions(matched), showAll);
  expect([shown.length, shown.at(-1)?.id]).toEqual([count, last]);
});
