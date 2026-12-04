// @vitest-environment node
import { expect, test } from 'vitest';
import type { SortValue } from './listColumns';
import { directionOf, nextSort, type SortDirection } from './sortChoice';

type Column = 'id' | 'title';

test.each<[string, SortValue<Column>, Column, SortValue<Column>]>([
  ['another column is sorted', 'id', 'title', 'title'],
  ['the same column is sorted ascending', 'title', 'title', '-title'],
  ['the same column is sorted descending', '-title', 'title', 'title'],
])('nextSort__when_%s__then_a_click_sorts_ascending_unless_it_was_ascending', (_case, current, column, next) => {
  expect(nextSort(current, column)).toBe(next);
});

test.each<[string, SortValue<Column>, SortDirection]>([
  ['another column is sorted', 'id', ''],
  ['the column is sorted ascending', 'title', 'asc'],
  ['the column is sorted descending', '-title', 'desc'],
])('directionOf__when_%s__then_the_heading_shows_that_direction_s_arrow', (_case, current, direction) => {
  expect(directionOf(current, 'title')).toBe(direction);
});
