import { expect, test } from 'vitest';
import type { components } from '../api/types.gen';
import { waitingGroups } from './waitingChips';

type WaitingView = components['schemas']['WaitingView'];
const TYPES = ['escalation', 'held-default', 'lead-answer', 'owner-question', 'helm-question', 'decision'];

function waiting(chosen: string[]): WaitingView {
  return { types: TYPES, chosen, counts: { escalation: 1, 'held-default': 0, 'lead-answer': 0, 'owner-question': 1, 'helm-question': 0, decision: 2 },
           items: [], module: '', priority: '', order: 'priority', open_id: '', previous_id: '', next_id: '', module_counts: {}, priority_counts: {} };
}

test.each([
  ['nothing is chosen', [], 'Decision', ['decision']],
  ['it alone is chosen', ['decision'], 'Decision', []],
  ['another is chosen', ['decision'], 'Escalation', ['escalation', 'decision']],
  ['an earlier one is chosen', ['escalation'], 'Decision', ['escalation', 'decision']],
])('waitingGroups__when_%s_and_a_type_chip_is_pressed__then_that_type_alone_is_toggled', (_case, chosen, label, types) => {
  const typeRow = waitingGroups(waiting(chosen), (changes) => JSON.stringify(changes.type))[0];
  expect(typeRow?.chips.find((chip) => chip.text === label)?.to).toBe(JSON.stringify(types));
});

test.each([
  ['no item without a priority, and it is not chosen', { none: 0 }, '', false],
  ['an item without a priority', { none: 2 }, '', true],
  ['it chosen with none to show', { none: 0 }, 'none', true],
] as const)('waitingGroups__when_there_is_%s__then_the_none_priority_chip_is_shown_only_if_it_has_a_count_or_is_chosen', (_case, priorityCounts, priority, shown) => {
  const view = { ...waiting([]), priority_counts: priorityCounts, priority } as WaitingView;
  const chips = waitingGroups(view, () => '/waiting').find((group) => group.name === 'Priority')?.chips ?? [];
  expect(chips.some((chip) => chip.text === 'none')).toBe(shown);
});
