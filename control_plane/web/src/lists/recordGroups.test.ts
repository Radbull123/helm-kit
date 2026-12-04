// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { authorGroup, type AuthorGroup } from './recordGroups';

// STANDARD section 4's groups, the same hand cases as the API's `by` filter (test_collection_queries.py).
test.each<[string, RecordReply, AuthorGroup]>([
  ['an owner id, whoever decided_by names', reply('decision', { decided_by: 'human:owner' }, { id: 'D-T-9001' }), 'owner'],
  ['a product id decided by a human', reply('decision', { decided_by: 'human:product' }, { id: 'D-P-9001' }), 'product'],
  ['a default', reply('decision', { decided_by: 'default:numbering' }, { id: 'D-L-9002' }), 'default'],
  ['an inference', reply('decision', { decided_by: 'inferred:review' }, { id: 'D-L-9003' }), 'inferred'],
  ['an agent', reply('decision', { decided_by: 'agent:billing' }, { id: 'D-L-9001' }), 'lead'],
  ['no decided_by', reply('decision', {}, { id: 'D-L-9004' }), 'lead'],
])('authorGroup__when_the_decision_is_%s__then_it_falls_in_its_standard_group', (_case, decision, group) => {
  expect(authorGroup(decision)).toBe(group);
});
