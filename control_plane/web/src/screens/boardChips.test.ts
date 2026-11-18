import { expect, test } from 'vitest';
import type { components } from '../api/types.gen';
import { boardGroups, SHOW_RETIRED, type BoardLink } from './boardChips';

type BoardView = components['schemas']['BoardView'];
const SHOWING_RETIRED: BoardView = {
  module: 'billing', iteration: '', iterations: ['it-1', 'retired'], columns: [], status: '', sort: '', direction: '', retired: true,
};
// Hands back the changes a chip asks for, so a case reads them instead of parsing a URL.
const asked: BoardLink = (changes) => JSON.stringify(changes);

test.each([
  ['the retired iteration', 'retired', { retired: '', iteration: '' }],
  ['another iteration', 'it-1', { retired: '', iteration: 'it-1' }],
] as const)('boardGroups__when_show_retired_is_turned_off_with_%s_chosen__then_the_link_keeps_the_iteration_only_if_it_is_not_retired', (_case, iteration, changes) => {
  const chip = boardGroups({ ...SHOWING_RETIRED, iteration }, asked)
    .flatMap((group) => group.chips)
    .find((candidate) => candidate.text === SHOW_RETIRED);
  expect(chip === undefined ? undefined : JSON.parse(chip.to)).toEqual(changes);
});
