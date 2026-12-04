// @vitest-environment node
import { expect, test } from 'vitest';
import type { MemoryReply } from './api/resources';
import { footLine, navigationFor, reloadNote, type NavItem } from './frame';

const READ_AT = '2026-11-18T09:00:00Z';  // 22:00:00 on 2026-11-18 in Auckland's summer time
const FIXED_LINKS: readonly NavItem[] = [
  { key: 'questions', to: '/questions', label: 'Questions' }, { key: 'decisions', to: '/decisions', label: 'Decisions' },
  { key: 'waiting', to: '/waiting', label: 'Waiting for you' }, { key: 'design', to: '/design', label: 'Design book' },
];

function memory(modules: readonly string[], reloadFailure: MemoryReply['reload_failure'] = null): MemoryReply {
  return { name: 'helm-memory', modules: [...modules], loaded_at: READ_AT, reload_failure: reloadFailure };
}

test.each<[string, readonly string[], readonly NavItem[]]>([
  ['two modules, one named with a space', ['billing', 'shipping ops'], [
    { key: 'board:billing', to: '/modules/billing/board', label: 'Billing board' },
    { key: 'board:shipping ops', to: '/modules/shipping%20ops/board', label: 'Shipping ops board' }, ...FIXED_LINKS]],
  ['no module', [], FIXED_LINKS],
])('navigationFor__when_memory_lists_%s__then_the_frame_links_one_board_each', (_case, modules, links) => {
  expect(navigationFor(memory(modules))).toEqual(links);
});

test.each<[string, MemoryReply, readonly (string | null)[]]>([
  ['no failure', memory([]), ['Read-only view of helm-memory, read at 2026-11-18 22:00:00.', null]],
  ['a failed re-read', memory([], { at: '2026-11-18T09:05:00Z', error: 'IsADirectoryError' }), [
    'Read-only view of helm-memory, read at 2026-11-18 22:00:00.',
    'Memory could not be re-read at 2026-11-18 22:05:00 (IsADirectoryError). Showing the copy read at 2026-11-18 22:00:00.']],
])('foot__when_memory_was_read_with_%s__then_it_names_the_read_shown', (_case, read, lines) => {
  expect([footLine(read), reloadNote(read)]).toEqual(lines);
});

test.each<[string, number | undefined, number | undefined]>([
  ['three waiting records', 3, 3],
  ['no waiting record, a known zero', 0, 0],
  ['not yet known', undefined, undefined],
])('navigationFor__when_the_waiting_count_is_%s__then_the_waiting_link_carries_it', (_case, waitingCount, shown) => {
  const waiting = navigationFor(memory([]), waitingCount).find((item) => item.key === 'waiting');
  expect(waiting?.count).toBe(shown);
});
