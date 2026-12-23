// @vitest-environment node
import { expect, test } from 'vitest';
import { foldedRows, type DigestMove } from './digestView';

function added(id: string, toStatus = 'pending'): DigestMove {
  return { id, title: 'Archive old invoices', from_status: 'new', to_status: toStatus, merges: [], next: null };
}

test.each<[string, readonly DigestMove[], readonly string[]]>([
  ['three consecutive ids', [added('BIL-098'), added('BIL-099'), added('BIL-100')], ['BIL-098..BIL-100 new → pending · 3 tasks']],
  ['a gap after two', [added('BIL-903'), added('BIL-904'), added('BIL-906')], ['BIL-903..BIL-904 new → pending · 2 tasks', 'BIL-906 · new → pending']],
  ['another prefix', [added('BIL-903'), added('INV-904')], ['BIL-903 · new → pending', 'INV-904 · new → pending']],
  ['another move', [added('BIL-903'), added('BIL-904', 'retired')], ['BIL-903 · new → pending', 'BIL-904 · new → retired']],
  ['one task alone', [added('BIL-903')], ['BIL-903 · new → pending']],
])('foldedRows__when_a_lane_holds_%s__then_only_neighbours_that_made_the_same_move_share_a_row', (_case, moves, lines) => {
  expect(foldedRows(moves).map((row) => row.line)).toEqual(lines);
});
