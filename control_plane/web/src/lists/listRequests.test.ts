// @vitest-environment node
import { hashKey } from '@tanstack/vue-query';
import { expect, test } from 'vitest';
import { BOARD_ADDRESS, boardParams } from '../board/boardView';
import { DECISIONS_ADDRESS, requestsOf as decisionRequests } from '../decisions/decisionsView';
import { QUESTIONS_ADDRESS, requestsOf as questionRequests } from '../questions/questionsView';
import type { CountedRequests } from './facets';
import { readChosen, SWITCH_ON } from './listAddress';

const OPEN = ['open', 'partial'];

// How many reads Vue Query makes: one per distinct key, hashed as Vue Query hashes it.
function distinctReads(requests: CountedRequests<object, string>): number {
  return new Set([requests.rows, ...Object.values(requests.facets)].map((query) => hashKey([query]))).size;
}

test.each<[string, object, object]>([
  ['questions showing open ones', questionRequests(readChosen({}, QUESTIONS_ADDRESS)).rows, { status: OPEN, sort: 'priority' }],
  ['decisions waiting for approval', decisionRequests(readChosen({ state: 'waiting' }, DECISIONS_ADDRESS)).rows,
    { status: ['pending-review'], sort: '-created' }],
  ['decisions replaced', decisionRequests(readChosen({ state: 'replaced' }, DECISIONS_ADDRESS)).rows,
    { status: ['superseded', 'revoked'], sort: '-created' }],
  ['a board with the retired switch off', boardParams('billing', readChosen({}, BOARD_ADDRESS)).rows,
    { module: 'billing', retired: false, sort: 'priority' }],
  ['a board with the retired switch on', boardParams('billing', readChosen({ retired: SWITCH_ON }, BOARD_ADDRESS)).rows,
    { module: 'billing', sort: 'priority' }],
  ['decisions with no sort chosen', decisionRequests(readChosen({ by: 'owner' }, DECISIONS_ADDRESS)).rows,
    { by: 'owner', sort: '-created' }],
])('rows__when_the_chosen_chip_is_%s__then_the_api_is_asked_for_the_raw_values', (_case, rows, asked) => {
  expect(rows).toEqual(asked);
});

test.each<[string, CountedRequests<object, string>, Readonly<Record<string, object>>, number]>([
  ['questions with a module and a priority chosen', questionRequests(readChosen({ module: 'billing', priority: 'P1' }, QUESTIONS_ADDRESS)), {
    state: { module: 'billing', priority: 'P1', sort: 'priority' },
    module: { status: OPEN, priority: 'P1', sort: 'priority' },
    priority: { status: OPEN, module: 'billing', sort: 'priority' },
    blocking: { status: OPEN, module: 'billing', priority: 'P1', sort: 'priority' },
  }, 4],
  ['questions with only their defaults', questionRequests(readChosen({}, QUESTIONS_ADDRESS)), {
    state: { sort: 'priority' },
    module: { status: OPEN, sort: 'priority' },
    priority: { status: OPEN, sort: 'priority' },
    blocking: { status: OPEN, sort: 'priority' },
  }, 2],
  ['decisions with nothing chosen', decisionRequests(readChosen({}, DECISIONS_ADDRESS)), {
    state: { sort: '-created' },
    by: { sort: '-created' },
  }, 1],
])('requestsOf__when_%s__then_each_facet_leaves_out_only_its_own_filter_and_equal_ones_are_one_read', (_case, requests, facets, reads) => {
  expect([requests.facets, distinctReads(requests)]).toEqual([facets, reads]);
});

test('boardParams__when_a_status_and_an_iteration_are_chosen__then_the_iteration_chips_ask_without_either', () => {
  const requests = boardParams('billing', readChosen({ status: 'blocked', iteration: 'I1' }, BOARD_ADDRESS));
  expect([requests.facets, distinctReads(requests)]).toEqual([
    { iteration: { module: 'billing', retired: false, sort: 'priority' } },
    2,
  ]);
});
