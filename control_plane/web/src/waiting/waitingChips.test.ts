// @vitest-environment node
import { hashKey } from '@tanstack/vue-query';
import { expect, test } from 'vitest';
import type { LocationQuery } from 'vue-router';
import { waitingResource, type WaitingEntry, type WaitingListQuery } from '../api/resources';
import type { ChipRow, CountedRequests, FacetItems } from '../lists/facets';
import { readChosen } from '../lists/listAddress';
import { entry, record } from './waitingFixtures';
import { chipsOf, requestsOf, WAITING_ADDRESS, type WaitingFacet } from './waitingView';

const BILLING_ESCALATION = entry('escalation', record('question', 'Q-billing-9001', 'billing', 'P1'));
const BILLING_OWNER = entry('owner-question', record('question', 'Q-billing-9005', 'billing', 'P0'));
const SHIPPING_OWNER = entry('owner-question', record('question', 'Q-shipping-9001', 'shipping', 'P3'));
const PENDING_DECISION = entry('decision', record('decision', 'D-L-9003'));
const EVERY = [BILLING_ESCALATION, BILLING_OWNER, SHIPPING_OWNER];

// How many reads Vue Query makes: one per distinct key, hashed as Vue Query hashes it.
function distinctReads(requests: CountedRequests<WaitingListQuery, WaitingFacet>): number {
  const queries = [requests.rows, ...Object.values(requests.facets)];
  return new Set(queries.map((query) => hashKey(waitingResource(query).key))).size;
}

function countsIn(rows: readonly ChipRow[], label: string): Readonly<Record<string, number | undefined>> {
  return Object.fromEntries((rows.find((row) => row.label === label)?.chips ?? []).map((chip) => [chip.text, chip.count]));
}

test.each<[string, LocationQuery, Readonly<Record<WaitingFacet, WaitingListQuery>>, number]>([
  ['a type, a module, a priority and an order chosen', { type: 'escalation', module: 'billing', priority: 'P1', order: 'oldest' }, {
    type: {},
    module: { reason: ['escalation'], priority: 'P1' },
    priority: { reason: ['escalation'], module: 'billing' },
    label: { reason: ['escalation'], module: 'billing', priority: 'P1', sort: 'since' },
  }, 4],
  // rows {label, sort}, {}, {label}: the label facet drops the order with the label, so it is the type facet's read.
  ['a label and the oldest first', { label: 'oauth2', order: 'oldest' },
    { type: {}, module: { label: 'oauth2' }, priority: { label: 'oauth2' }, label: {} }, 3],
  // rows (also the label facet), {}, {priority}, {module}: with no label the label facet is the rows' own read.
  ['a module, a priority and the oldest first', { module: 'billing', priority: 'P1', order: 'oldest' }, {
    type: {},
    module: { priority: 'P1' },
    priority: { module: 'billing' },
    label: { module: 'billing', priority: 'P1', sort: 'since' },
  }, 4],
  ['only the defaults', {}, { type: {}, module: {}, priority: {}, label: {} }, 1],
  ['the oldest first', { order: 'oldest' }, { type: {}, module: {}, priority: {}, label: { sort: 'since' } }, 2],
  ['a label chosen', { label: 'oauth2' }, { type: {}, module: { label: 'oauth2' }, priority: { label: 'oauth2' }, label: {} }, 2],
  ['the retired switch on', { retired: '1' }, { type: { retired: true }, module: { retired: true }, priority: { retired: true }, label: { retired: true } }, 1],
])('requestsOf__when_%s__then_the_type_chips_count_every_waiting_record', (_case, query, facets, reads) => {
  const requests = requestsOf(readChosen(query, WAITING_ADDRESS));
  expect([requests.facets, distinctReads(requests)]).toEqual([facets, reads]);
});

test.each<[string, LocationQuery, FacetItems<WaitingFacet, WaitingEntry>, string, Readonly<Record<string, number | undefined>>]>([
  ['a type that counts nothing and is not chosen', {}, { type: EVERY }, 'Type', { All: 3, Escalation: 1, 'Owner question': 2 }],
  ['a type that counts nothing but is chosen', { type: 'decision' }, { type: EVERY }, 'Type',
    { All: 3, Escalation: 1, 'Owner question': 2, Decision: 0 }],
  ['no record without a priority, and P2 counting nothing', {}, { priority: EVERY }, 'Priority',
    { all: undefined, P0: 1, P1: 1, P2: 0, P3: 1 }],
  ['none chosen while it counts nothing', { priority: 'none' }, { priority: EVERY }, 'Priority',
    { all: undefined, P0: 1, P1: 1, P2: 0, P3: 1, none: 0 }],
  ['a module that counts nothing once a type is chosen', { type: 'escalation' }, { type: EVERY, module: [BILLING_ESCALATION] }, 'Module',
    { all: undefined, billing: 1, shipping: 0 }],
])('chipsOf__when_%s__then_only_a_type_or_the_none_chip_counting_nothing_unchosen_is_hidden', (_case, query, facets, label, counts) => {
  expect(countsIn(chipsOf(readChosen(query, WAITING_ADDRESS), facets), label)).toStrictEqual(counts);
});

test.each<[string, LocationQuery, string, string]>([
  ['decision added to the escalations chosen', { type: 'escalation' }, 'Decision', '/waiting?type=escalation&type=decision'],
  ['escalation taken out of escalations and decisions', { type: ['escalation', 'decision'] }, 'Escalation', '/waiting?type=decision'],
  ['All, with two types chosen', { type: ['escalation', 'decision'] }, 'All', '/waiting'],
  ['decision added while an item is open, which the new list may not hold', { type: 'escalation', open: 'Q-billing-9001' },
    'Decision', '/waiting?type=escalation&type=decision'],
])('chipsOf__when_%s__then_the_type_chip_links_to_that_set_in_precedence_order', (_case, query, text, href) => {
  const rows = chipsOf(readChosen(query, WAITING_ADDRESS), { type: [...EVERY, PENDING_DECISION] });
  expect(rows.find((row) => row.label === 'Type')?.chips.find((chip) => chip.text === text)?.href).toBe(href);
});
