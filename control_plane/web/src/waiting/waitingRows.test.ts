// @vitest-environment node
import { expect, test } from 'vitest';
import type { WaitingEntry } from '../api/resources';
import { entry, record } from './waitingFixtures';
import { isNamedRow, openedOf, stepsOf, waited } from './waitingView';

const OWNER = entry('owner-question', record('question', 'Q-billing-9005'));
const ESCALATED = entry('escalation', record('question', 'Q-billing-9001'),
  { bound: { id: 'E-9001', kind: 'escalation' }, escalation: record('escalation', 'E-9001'), bound_section: 'Recommendation' });
const HELD = entry('held-default', record('question', 'Q-billing-9002'),
  { bound: { id: 'D-L-9001', kind: 'decision' }, held_answer: record('decision', 'D-L-9001'), bound_section: 'Decision', verdict: true });
const LEAD = entry('lead-answer', record('question', 'Q-shipping-9003'), { held_answer: record('decision', 'D-L-9002') });
const ROWS = [OWNER, ESCALATED, HELD, LEAD];
const THREE = [OWNER, ESCALATED, HELD];
const SINCE = '2026-03-10T09:00:00Z';  // 2026-03-10 in UTC, 22:00 that day in Auckland, the zone the tests run in

test.each<[string, readonly WaitingEntry[], string, number | null]>([
  ['a record by its id', ROWS, 'Q-billing-9002', 2],
  ['a held default by the decision its verdict binds to', ROWS, 'D-L-9001', 2],
  ['a lead answer by the decision it holds, which no verdict binds to', ROWS, 'D-L-9002', 0],
  ["an escalated question by its escalation's own id, which is no verdict", ROWS, 'E-9001', 0],
  ['nothing', ROWS, '', 0],
  ['an id no longer listed, as an item answered meanwhile', ROWS, 'Q-billing-9099', 0],
  ['nothing, with no row', [], '', null],
])('openedOf__when_the_address_names_%s__then_that_row_opens_or_else_the_first', (_case, rows, open, position) => {
  expect(openedOf(rows, open)).toBe(position);
});

test.each<[string, string, boolean]>([
  ['a record by its id', 'Q-billing-9002', true],
  ['an id no longer listed, as an item answered meanwhile', 'Q-billing-9099', false],
  ['nothing', '', false],
])('isNamedRow__when_the_address_names_%s__then_only_a_listed_row_counts', (_case, open, named) => {
  expect(isNamedRow(ROWS, open)).toBe(named);
});

test.each<[string, readonly WaitingEntry[], number, readonly (string | null)[]]>([
  ['the middle row', THREE, 1, ['Q-billing-9005', 'Q-billing-9001', 'Q-billing-9002', '2 of 3']],
  ['the first row', THREE, 0, [null, 'Q-billing-9005', 'Q-billing-9001', '1 of 3']],
  ['the last row', THREE, 2, ['Q-billing-9001', 'Q-billing-9002', null, '3 of 3']],
  ['the only row', [OWNER], 0, [null, 'Q-billing-9005', null, '1 of 1']],
])('stepsOf__when_the_row_shown_is_%s__then_previous_and_next_are_its_neighbours_and_its_place_is_k_of_n', (_case, rows, position, steps) => {
  const found = stepsOf(rows, position);
  expect([found?.previous?.record.id ?? null, found?.shown.record.id ?? null, found?.next?.record.id ?? null, found?.place ?? null])
    .toEqual(steps);
});

test.each<[string, string | null, Date, string]>([
  ['the day it waits from', SINCE, new Date(2026, 2, 10, 23), 'today'],
  ['the next day', SINCE, new Date(2026, 2, 11, 15), '1 day'],
  ['two days on', SINCE, new Date(2026, 2, 12, 15), '2 days'],
  ['a UTC day later than the browser\'s today', '2026-03-11T01:00:00Z', new Date(2026, 2, 10, 23), 'today'],
  ['no time to wait from', null, new Date(2026, 2, 12, 15), ''],
  ['just past local midnight, the UTC day still the one before', SINCE, new Date(2026, 2, 11, 0, 30), '1 day'],
])('waited__when_%s__then_it_reads_as_whole_days_to_the_browser_s_today', (_case, since, now, shown) => {
  expect(waited(since, now)).toBe(shown);
});
