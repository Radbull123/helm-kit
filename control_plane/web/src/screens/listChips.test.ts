import { expect, test } from 'vitest';
import type { components } from '../api/types.gen';
import { NO_PRIORITY } from '../components/filters';
import { questionsGroups } from './listChips';

type QuestionsView = components['schemas']['QuestionsView'];
const QUESTIONS: QuestionsView = {
  rows: [], q: '', state: 'open', module: '', priority: '', blocking: false, sort: 'priority', direction: 'asc',
};
const link = (): string => '/questions';

test.each([
  ['no question without a priority, and it is not chosen', { ...QUESTIONS, priority_counts: { P0: 1, none: 0 } }, false],
  ['a question without a priority', { ...QUESTIONS, priority_counts: { none: 2 } }, true],
  ['it chosen with none to show', { ...QUESTIONS, priority: NO_PRIORITY, priority_counts: { none: 0 } }, true],
] as const)('questionsGroups__when_there_is_%s__then_the_none_priority_chip_is_shown_only_if_it_has_a_count_or_is_chosen', (_case, view, shown) => {
  const chips = questionsGroups(view, link).find((group) => group.name === 'Priority')?.chips ?? [];
  expect(chips.some((chip) => chip.text === NO_PRIORITY)).toBe(shown);
});
