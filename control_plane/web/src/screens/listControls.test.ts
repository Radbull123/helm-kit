import { expect, test } from 'vitest';
import { heldBackLine, nextSort } from './listControls';

test.each([
  ['a new column, while another is sorted descending', { sort: 'priority', direction: 'desc' }, { sort: 'created', dir: 'asc' }],
  ['the sorted column, ascending', { sort: 'created', direction: 'asc' }, { sort: 'created', dir: 'desc' }],
  ['the sorted column, descending', { sort: 'created', direction: 'desc' }, { sort: 'created', dir: 'asc' }],
] as const)('nextSort__when_the_created_header_is_drawn_over_%s__then_it_links_ascending_unless_it_flips_the_sorted_column', (_case, current, change) => {
  expect(nextSort(current, 'created')).toEqual(change);
});

test.each([
  ['rows held back', 200, 250, 'Showing 200 of 250'],
  ['every matched row', 4, 4, null],
] as const)('heldBackLine__when_the_list_shows_%s__then_the_foot_says_so_only_if_rows_are_held_back', (_case, shown, matched, line) => {
  expect(heldBackLine(shown, matched)).toBe(line);
});
