import { expect, test } from 'vitest';
import { iterationContext } from './boardCards';

test.each([
  ['an iteration', 'it-1', 'In it-1'],
  ['no iteration', null, undefined],
] as const)('iterationContext__when_a_task_has_%s__then_the_card_names_it_only_if_there_is_one', (_case, iteration, line) => {
  expect(iterationContext(iteration)).toBe(line);
});
