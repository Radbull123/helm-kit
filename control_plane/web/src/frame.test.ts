// @vitest-environment node
import { expect, test } from 'vitest';
import type { MemoryReply, WaitingReply } from './api/resources';
import { footLine, navigationFor, reloadNote, type NavItem } from './frame';
import { withLabel } from './lists/listAddress';
import { WAITING_DECISIONS_PATH } from './paths';
import { entry, record } from './waiting/waitingFixtures';

const READ_AT = '2026-11-18T09:00:00Z';  // 22:00:00 on 2026-11-18 in Auckland's summer time
const FIXED_LINKS: readonly NavItem[] = [
  { key: 'questions', to: '/questions', label: 'Questions' }, { key: 'decisions', to: '/decisions', label: 'Decisions' },
  { key: 'waiting', to: '/waiting', label: 'Waiting for you' }, { key: 'digest', to: '/digest', label: 'Digest' },
  { key: 'design', to: '/design', label: 'Design book' },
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

test.each<[string, WaitingReply | undefined, number | undefined]>([
  ['a record and a file that cannot be read', { items: [entry('decision', record('decision', 'D-T-9101'))], unread: [{ name: 'modules/billing/roadmap.json', problem: 'x' }] }, 2],
  ['nothing, a known zero', { items: [], unread: [] }, 0],
  ['not yet known', undefined, undefined],
])('navigationFor__when_the_waiting_list_holds_%s__then_the_waiting_link_counts_it', (_case, waiting, shown) => {
  expect(navigationFor(memory([]), waiting).find((item) => item.key === 'waiting')?.count).toBe(shown);
});

const hrefsOf = (links: readonly NavItem[]): readonly string[] => links.map((link) => link.to);

test.each<[string, () => readonly string[], readonly string[]]>([
  ['the top bar with no label', () => hrefsOf(navigationFor(memory(['billing', 'shipping']), undefined, '')),
    ['/modules/billing/board', '/modules/shipping/board', '/questions', '/decisions', '/waiting', '/digest', '/design']],
  ['the top bar with the label oauth2', () => hrefsOf(navigationFor(memory(['billing', 'shipping']), undefined, 'oauth2')),
    ['/modules/billing/board?label=oauth2', '/modules/shipping/board?label=oauth2', '/questions?label=oauth2', '/decisions?label=oauth2',
      '/waiting?label=oauth2', '/digest', '/design']],
  ['the verdicts link, whose href already has a query', () => [withLabel(WAITING_DECISIONS_PATH, 'oauth2')],
    ['/waiting?type=decision&type=held-default&label=oauth2']],
])('links__when_%s__then_each_link_between_the_four_screens_carries_the_label_and_the_design_book_s_does_not', (_case, hrefs, expected) => {
  expect(hrefs()).toEqual(expected);
});
