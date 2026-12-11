// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply, RETIRED_MARK } from '../record/replyFixtures';
import { authorGroup, isRetired, type AuthorGroup } from './recordGroups';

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

test.each<[string, RecordReply, boolean]>([
  ['all four fields set', reply('question', RETIRED_MARK), true],
  ['only retired_at set', reply('decision', { retired_at: RETIRED_MARK.retired_at }), true],
  ['a number in retired_by', reply('task', { retired_by: 7 }), true],
  ['the four null, as a task the CLI never retired carries them',
    reply('task', { retired_reason: null, retired_at: null, retired_by: null, retired_decision: null }), false],
  ['an empty list in retired_reason', reply('decision', { retired_reason: [] }), false],
  ['a non-empty list in retired_reason', reply('decision', { retired_reason: ['stale'] }), true],
  ['an iteration named retired and no mark', reply('task', { iteration: 'retired' }), false],
])('isRetired__when_the_record_has_%s__then_it_is_retired_exactly_when_any_of_the_four_fields_holds_a_value', (_case, record, retired) => {
  expect(isRetired(record)).toBe(retired);
});
