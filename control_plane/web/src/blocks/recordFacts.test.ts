import { expect, test } from 'vitest';
import type { components } from '../api/types.gen';
import { answerLine, heldSections, prSections, priorityOf, railFacts, recordLabels } from './recordFacts';

type Answer = components['schemas']['Answer'];
type WaitingItem = components['schemas']['WaitingItem'];

test.each([
  ['blocking work and two tags', [{ label: 'Blocks work', tokens: [{ text: 'true' }] }, { label: 'Tags', tokens: [{ text: 'owner, taste' }] }],
    [{ text: 'blocks', hue: 'red' }, { text: 'owner', hue: 'plain' }, { text: 'taste', hue: 'plain' }]],
  ['neither', [{ label: 'Blocks work', tokens: [{ text: 'false' }] }, { label: 'Where', tokens: [{ text: 'billing' }] }], []],
])('recordLabels__when_the_facts_say_%s__then_blocking_comes_first_then_each_tag', (_case, facts, labels) => {
  expect(recordLabels(facts)).toEqual(labels);
});

const DECISION = [{ id: 'D-T-0002', kind: 'decision' }] as const;
test.each([
  ['every part', { decision: [...DECISION], replaced: [{ id: 'D-T-0001', kind: 'decision' }], by: 'Owner', at: '2026-11-02', text: [] },
    [{ id: 'D-T-0002', kind: 'decision' }, { text: ' · ' }, { text: 'replaces ' }, { id: 'D-T-0001', kind: 'decision' }, { text: ' · ' }, { text: 'Owner' },
      { text: ' · ' }, { text: '2026-11-02' }]],
  ['only the decision and the day', { decision: [...DECISION], replaced: null, by: null, at: '2026-11-02', text: [] },
    [{ id: 'D-T-0002', kind: 'decision' }, { text: ' · ' }, { text: '2026-11-02' }]],
] as [string, Answer, unknown[]][])('answerLine__when_the_answer_gives_%s__then_only_those_parts_stand_set_apart_by_a_dot', (_case, answer, line) => {
  expect(answerLine(answer)).toEqual(line);
});

test.each([
  ['two PRs', [12, 34], [{ name: 'PRs', tokens: [{ pr: 12 }, { text: ' ' }, { pr: 34 }] }]],
  ['none', [], []],
])('prSections__when_the_record_has_%s__then_a_PRs_section_stands_only_if_there_are_PRs', (_case, prs, sections) => {
  expect(prSections(prs)).toEqual(sections);
});

test.each([
  ['a held default', { held_decision: 'D-T-0005', held_statement: 'keep weekly' }, [{ name: 'Held answer D-T-0005', tokens: [{ text: 'keep weekly' }] }]],
  ['no held default', { held_decision: null, held_statement: null }, []],
  ['no reply', undefined, []],
] as [string, Partial<WaitingItem> | undefined, unknown[]][])('heldSections__when_the_reply_has_%s__then_a_held_answer_section_stands_only_for_a_held_default', (_case, reply, sections) => {
  expect(heldSections(reply as WaitingItem | undefined)).toEqual(sections);
});

test('priorityOf__when_the_facts_carry_a_priority__then_it_is_the_badge_and_the_rail_leaves_it_out', () => {
  const priorityFact = { label: 'Priority', tokens: [{ text: 'P1' }] };
  const whereFact = { label: 'Where', tokens: [{ text: 'billing' }] };
  expect(priorityOf([priorityFact, whereFact])).toBe('P1');
  expect(railFacts([priorityFact, whereFact])).toEqual([{ name: 'Where', tokens: [{ text: 'billing' }] }]);
  expect(priorityOf([whereFact])).toBeNull();
});
