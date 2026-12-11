// @vitest-environment node
import { hashKey } from '@tanstack/vue-query';
import { expect, test } from 'vitest';
import { collectionResource, type ListedCollection } from '../api/resources';
import { BOARD_ADDRESS, boardParams } from '../board/boardView';
import { DECISIONS_ADDRESS, requestsOf as decisionRequests } from '../decisions/decisionsView';
import { QUESTIONS_ADDRESS, requestsOf as questionRequests } from '../questions/questionsView';
import type { CountedRequests } from './facets';
import { readChosen, SWITCH_ON } from './listAddress';
import { requestsOf as waitingRequests, WAITING_ADDRESS } from '../waiting/waitingView';
import { searchReads } from '../search/searchView';

const OPEN = ['open', 'partial'];

// How many reads Vue Query makes: one per distinct key, the key useCountedList asks for, hashed as Vue Query hashes it.
function distinctReads(collection: ListedCollection, requests: CountedRequests<object, string>): number {
  const queries = [requests.rows, ...Object.values(requests.facets)];
  return new Set(queries.map((query) => hashKey(collectionResource(collection, query).key))).size;
}

test.each<[string, object, object]>([
  ['questions showing open ones', questionRequests(readChosen({}, QUESTIONS_ADDRESS)).rows, { status: OPEN, sort: 'priority' }],
  ['decisions waiting for approval', decisionRequests(readChosen({ state: 'waiting' }, DECISIONS_ADDRESS)).rows,
    { status: ['pending-review'], sort: '-created' }],
  ['decisions replaced', decisionRequests(readChosen({ state: 'replaced' }, DECISIONS_ADDRESS)).rows,
    { status: ['superseded', 'revoked'], sort: '-created' }],
  ['a board with the retired switch off', boardParams('billing', readChosen({}, BOARD_ADDRESS)).rows,
    { module: 'billing', sort: 'priority' }],
  ['a board with the retired switch on', boardParams('billing', readChosen({ retired: SWITCH_ON }, BOARD_ADDRESS)).rows,
    { module: 'billing', retired: true, sort: 'priority' }],
  ['decisions with no sort chosen and words typed', decisionRequests(readChosen({ by: 'owner', q: 'invoice' }, DECISIONS_ADDRESS)).rows,
    { by: 'owner', q: 'invoice', sort: '-created' }],
  ['waiting types, given decisions first', waitingRequests(readChosen({ type: ['decision', 'escalation'] }, WAITING_ADDRESS)).rows,
    { reason: ['escalation', 'decision'] }],
  ['the oldest waiting first', waitingRequests(readChosen({ order: 'oldest' }, WAITING_ADDRESS)).rows, { sort: 'since' }],
  ['the newest waiting first', waitingRequests(readChosen({ order: 'newest' }, WAITING_ADDRESS)).rows, { sort: '-since' }],
  ['waiting in priority order, the API default', waitingRequests(readChosen({ order: 'priority' }, WAITING_ADDRESS)).rows, {}],
  ['a board with a label', boardParams('billing', readChosen({ label: 'oauth2' }, BOARD_ADDRESS)).rows,
    { module: 'billing', sort: 'priority', label: 'oauth2' }],
  ['questions with a label', questionRequests(readChosen({ label: 'oauth2' }, QUESTIONS_ADDRESS)).rows, { status: OPEN, label: 'oauth2', sort: 'priority' }],
  ['decisions with a label', decisionRequests(readChosen({ label: 'oauth2' }, DECISIONS_ADDRESS)).rows, { label: 'oauth2', sort: '-created' }],
  ['waiting with a label', waitingRequests(readChosen({ label: 'oauth2' }, WAITING_ADDRESS)).rows, { label: 'oauth2' }],
  ['questions with the retired switch on', questionRequests(readChosen({ retired: SWITCH_ON }, QUESTIONS_ADDRESS)).rows,
    { status: OPEN, retired: true, sort: 'priority' }],
  ['decisions with the retired switch on', decisionRequests(readChosen({ retired: SWITCH_ON }, DECISIONS_ADDRESS)).rows,
    { retired: true, sort: '-created' }],
  ['waiting with the retired switch on', waitingRequests(readChosen({ retired: SWITCH_ON }, WAITING_ADDRESS)).rows, { retired: true }],
  ['search hits with the retired switch on', searchReads('invoice', true).hits, { q: 'invoice', limit: 100, retired: true }],
  ['search hits with the retired switch off', searchReads('invoice', false).hits, { q: 'invoice', limit: 100 }],
])('rows__when_the_chosen_chip_is_%s__then_the_api_is_asked_for_the_raw_values', (_case, rows, asked) => {
  expect(rows).toEqual(asked);
});

test.each<[string, ListedCollection, CountedRequests<object, string>, Readonly<Record<string, object>>, number]>([
  ['questions with a module and a priority chosen', 'questions', questionRequests(readChosen({ module: 'billing', priority: 'P1' }, QUESTIONS_ADDRESS)), {
    state: { module: 'billing', priority: 'P1', sort: 'priority' },
    module: { status: OPEN, priority: 'P1', sort: 'priority' },
    priority: { status: OPEN, module: 'billing', sort: 'priority' },
    blocking: { status: OPEN, module: 'billing', priority: 'P1', sort: 'priority' },
    label: { status: OPEN, module: 'billing', priority: 'P1', sort: 'priority' },
  }, 4],
  ['questions with only their defaults', 'questions', questionRequests(readChosen({}, QUESTIONS_ADDRESS)), {
    state: { sort: 'priority' },
    module: { status: OPEN, sort: 'priority' },
    priority: { status: OPEN, sort: 'priority' },
    blocking: { status: OPEN, sort: 'priority' },
    label: { status: OPEN, sort: 'priority' },
  }, 2],
  ['decisions with nothing chosen', 'decisions', decisionRequests(readChosen({}, DECISIONS_ADDRESS)), {
    state: { sort: '-created' },
    by: { sort: '-created' },
    label: { sort: '-created' },
  }, 1],
  ['questions with a label chosen', 'questions', questionRequests(readChosen({ label: 'oauth2' }, QUESTIONS_ADDRESS)), {
    state: { label: 'oauth2', sort: 'priority' },
    module: { status: OPEN, label: 'oauth2', sort: 'priority' },
    priority: { status: OPEN, label: 'oauth2', sort: 'priority' },
    blocking: { status: OPEN, label: 'oauth2', sort: 'priority' },
    label: { status: OPEN, sort: 'priority' },
  }, 3],
  ['decisions with a label chosen', 'decisions', decisionRequests(readChosen({ label: 'oauth2' }, DECISIONS_ADDRESS)), {
    state: { label: 'oauth2', sort: '-created' }, by: { label: 'oauth2', sort: '-created' }, label: { sort: '-created' },
  }, 2],
  ['a board with nothing chosen', 'tasks', boardParams('billing', readChosen({}, BOARD_ADDRESS)), {
    iteration: { module: 'billing', sort: 'priority' }, label: { module: 'billing', sort: 'priority' },
  }, 1],
  ['a board with a label chosen', 'tasks', boardParams('billing', readChosen({ label: 'oauth2' }, BOARD_ADDRESS)), {
    iteration: { module: 'billing', sort: 'priority', label: 'oauth2' },
    label: { module: 'billing', sort: 'priority' },
  }, 2],
  ['a board with the retired switch on', 'tasks', boardParams('billing', readChosen({ retired: SWITCH_ON }, BOARD_ADDRESS)), {
    iteration: { module: 'billing', retired: true, sort: 'priority' }, label: { module: 'billing', retired: true, sort: 'priority' },
  }, 1],
])('requestsOf__when_%s__then_each_facet_leaves_out_only_its_own_filter_and_equal_ones_are_one_read', (_case, collection, requests, facets, reads) => {
  expect([requests.facets, distinctReads(collection, requests)]).toEqual([facets, reads]);
});

test('boardParams__when_a_status_and_an_iteration_are_chosen__then_the_iteration_chips_ask_without_either', () => {
  const requests = boardParams('billing', readChosen({ status: 'blocked', iteration: 'I1' }, BOARD_ADDRESS));
  expect([requests.facets, distinctReads('tasks', requests)]).toEqual([
    { iteration: { module: 'billing', sort: 'priority' },
      label: { module: 'billing', status: ['blocked'], iteration: 'I1', sort: 'priority' } },
    2,
  ]);
});
