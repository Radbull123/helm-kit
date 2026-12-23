// @vitest-environment node
import { expect, test } from 'vitest';
import type { LocationQuery } from 'vue-router';
import { BOARD_ADDRESS } from '../board/boardView';
import { DECISIONS_ADDRESS } from '../decisions/decisionsView';
import { QUESTIONS_ADDRESS } from '../questions/questionsView';
import { WAITING_ADDRESS } from '../waiting/waitingView';
import { addressOf, hrefOf, readChosen, type AddressSpec } from './listAddress';

const LONGEST = 'w'.repeat(200);  // FILTER_TEXT_MAX, written out
const LONGEST_LABEL = `control-${'w'.repeat(192)}`;  // a label's words are joined by hyphens
const LONGEST_ASTRAL = '𝔸'.repeat(200);  // 200 characters, 400 UTF-16 units
const QUESTION_DEFAULTS = { state: 'open', module: '', priority: '', blocking: false, q: '', sort: 'priority', label: '' };
const BOARD_DEFAULTS = { status: '', iteration: '', retired: false, sort: 'priority', label: '' };
const WAITING_DEFAULTS = { type: [], module: '', priority: '', order: 'priority', open: '', label: '' };

test.each<[string, AddressSpec, LocationQuery, Readonly<Record<string, string | boolean | readonly string[]>>]>([
  ['questions with a priority and a name they do not offer', QUESTIONS_ADDRESS,
    { state: 'all', module: 'billing', priority: 'P7', blocking: '1', colour: 'x' },
    { ...QUESTION_DEFAULTS, state: 'all', module: 'billing', blocking: true }],
  ['decisions with a sort they do not offer', DECISIONS_ADDRESS, { state: 'replaced', by: 'lead', sort: 'size', limit: 'all' },
    { state: 'replaced', by: 'lead', q: '', sort: '-created', limit: true, label: '' }],
  ['a board with every filter, its iteration and label of the longest length', BOARD_ADDRESS,
    { status: 'blocked', iteration: LONGEST, retired: '1', sort: '-created', label: LONGEST_LABEL },
    { status: 'blocked', iteration: LONGEST, retired: true, sort: '-created', label: LONGEST_LABEL }],
  ['a board with an iteration one past the longest', BOARD_ADDRESS, { iteration: `${LONGEST}x` }, BOARD_DEFAULTS],
  ['questions with words outside the basic plane, one past the longest', QUESTIONS_ADDRESS, { q: `${LONGEST_ASTRAL}𝔸` },
    { ...QUESTION_DEFAULTS, q: LONGEST_ASTRAL }],
  ['questions with a name given twice', QUESTIONS_ADDRESS, { state: ['all', 'open'] }, { ...QUESTION_DEFAULTS, state: 'all' }],
  ['an old waiting link with two types, decisions first', WAITING_ADDRESS, { type: ['decision', 'held-default'] },
    { ...WAITING_DEFAULTS, type: ['held-default', 'decision'] }],
  ['waiting with a type it does not offer', WAITING_ADDRESS, { type: ['foo', 'escalation'] }, { ...WAITING_DEFAULTS, type: ['escalation'] }],
  ['questions with a label in capitals with a space', QUESTIONS_ADDRESS, { label: 'Control Plane' }, QUESTION_DEFAULTS],
  ['waiting with a label one past the longest', WAITING_ADDRESS, { label: `${LONGEST}w` }, WAITING_DEFAULTS],
])('readChosen__when_the_address_holds_%s__then_only_offered_values_are_kept_and_the_rest_fall_back', (_case, spec, query, chosen) => {
  expect(readChosen(query, spec)).toEqual(chosen);
});

test('hrefOf__when_a_repeated_choice_holds_two_values__then_the_address_names_each_once_in_order_and_reads_back_the_same', () => {
  const chosen = readChosen({ type: ['decision', 'held-default'] }, WAITING_ADDRESS);
  const href = hrefOf('/waiting', addressOf(chosen, WAITING_ADDRESS));
  const readBack = readChosen({ type: new URLSearchParams(href.slice(href.indexOf('?') + 1)).getAll('type') }, WAITING_ADDRESS);
  expect([href, readBack]).toEqual(['/waiting?type=held-default&type=decision', chosen]);
});
