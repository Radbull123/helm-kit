import { expect, test } from 'vitest';
import { recordLabels } from './recordFacts';

test.each([
  ['blocking work and two tags', [{ label: 'Blocks work', tokens: [{ text: 'true' }] }, { label: 'Tags', tokens: [{ text: 'owner, taste' }] }],
    [{ text: 'blocks', hue: 'red' }, { text: 'owner', hue: 'plain' }, { text: 'taste', hue: 'plain' }]],
  ['neither', [{ label: 'Blocks work', tokens: [{ text: 'false' }] }, { label: 'Where', tokens: [{ text: 'billing' }] }], []],
])('recordLabels__when_the_facts_say_%s__then_blocking_comes_first_then_each_tag', (_case, facts, labels) => {
  expect(recordLabels(facts)).toEqual(labels);
});
