// @vitest-environment node
import { expect, test } from 'vitest';
import type { WaitingEntry } from '../api/resources';
import { entry, record } from './waitingFixtures';
import { approvedOf, heldOf, optionsOf, questionOf, type AskedText } from './waitingView';

const TEAM_OPTIONS = 'Pay by card, or pay by cheque.';
const ESCALATION_OPTIONS = 'Pay from the billing account, or from the reserve.';
const HELD_DECISION = record('decision', 'D-L-9001', 'billing', null, { Decision: 'Number the invoices per year.' });
const HELD_DEFAULT = entry('held-default', record('question', 'Q-billing-9002'),
  { bound: { id: 'D-L-9001', kind: 'decision' }, bound_section: 'Decision', verdict: true, held_answer: HELD_DECISION });

function shownOf(asked: AskedText | null): readonly (string | null)[] {
  return [asked?.text ?? null, asked?.source.id ?? null];
}

// A question tagged for the owner with options of its own, escalated by E-9001 with the sections given.
function escalated(escalationSections: Readonly<Record<string, string>>): WaitingEntry {
  return entry('escalation', record('question', 'Q-billing-9001', 'billing', null, { 'Options the team sees': TEAM_OPTIONS }), {
    bound: { id: 'E-9001', kind: 'escalation' }, bound_section: 'Recommendation',
    escalation: record('escalation', 'E-9001', 'billing', null, escalationSections),
  });
}

test.each<[string, WaitingEntry, readonly (string | null)[]]>([
  ['an escalated question whose own options differ', escalated({ Options: ESCALATION_OPTIONS }), [ESCALATION_OPTIONS, 'E-9001']],
  ['an owner question with a stray Options heading', entry('owner-question', record('question', 'Q-billing-9005', 'billing', null,
    { 'Options the team sees': 'Send it by post, or by courier.', Options: 'A stray heading.' })), ['Send it by post, or by courier.', 'Q-billing-9005']],
  ['an escalation shown as itself', entry('escalation', record('escalation', 'E-9003', 'shipping', null, { Options: 'By road, or by rail.' }),
    { bound_section: 'Recommendation' }), ['By road, or by rail.', 'E-9003']],
  ['a question whose options read none', entry('owner-question', record('question', 'Q-billing-9006', 'billing', null,
    { 'Options the team sees': 'none' })), [null, null]],
  ['a question that carries only an Options heading', entry('owner-question', record('question', 'Q-billing-9005', 'billing', null,
    { Options: 'A stray heading.' })), [null, null]],
  ['a decision, even with an Options heading', entry('decision', record('decision', 'D-L-9003', 'billing', null, { Options: 'A or B.' }),
    { bound_section: 'Decision', verdict: true }), [null, null]],
  ["an escalation whose options read none, its question's own set", escalated({ Options: 'none' }), [null, null]],
])('optionsOf__when_the_item_is_%s__then_its_options_come_from_the_section_its_kind_s_writer_writes', (_case, waiting, shown) => {
  expect(shownOf(optionsOf(waiting))).toEqual(shown);
});

test.each<[string, WaitingEntry, readonly (string | null)[]]>([
  ["an escalation's recommendation", escalated({ Recommendation: 'Use the reserve this month.' }), ['Use the reserve this month.', 'E-9001']],
  ["a question's own section", entry('owner-question', record('question', 'Q-billing-9005', 'billing', null,
    { 'What the team would do': 'Send it by courier.' })), ['Send it by courier.', 'Q-billing-9005']],
  ["a held default's decision", HELD_DEFAULT, ['Number the invoices per year.', 'D-L-9001']],
  ['a bound section that reads none', escalated({ Recommendation: 'none' }), [null, null]],
])('approvedOf__when_the_bound_record_is_%s__then_it_is_the_section_the_reply_names', (_case, waiting, shown) => {
  expect(shownOf(approvedOf(waiting))).toEqual(shown);
});

test.each<[string, WaitingEntry, readonly (string | null)[]]>([
  ['a lead answer', entry('lead-answer', record('question', 'Q-shipping-9003'),
    { held_answer: record('decision', 'D-L-9002', 'shipping', null, { Decision: 'Ship on Mondays.' }) }), ['Ship on Mondays.', 'D-L-9002']],
  ['a held default, whose held answer is the record it binds to', HELD_DEFAULT, [null, null]],
])('heldOf__when_the_item_is_%s__then_the_held_answer_shows_only_when_the_reply_does_not_bind_to_it', (_case, waiting, shown) => {
  expect(shownOf(heldOf(waiting))).toEqual(shown);
});

test.each<[string, WaitingEntry, readonly (string | null)[]]>([
  ['a question', entry('owner-question', record('question', 'Q-billing-9005', 'billing', null, { Question: 'How is the invoice sent?' })),
    ['How is the invoice sent?', 'Q-billing-9005']],
  ['an escalation shown as itself', entry('escalation', record('escalation', 'E-9003', 'shipping', null, { Question: 'A stray question.' }),
    { bound_section: 'Recommendation' }), [null, null]],
])('questionOf__when_the_record_shown_is_%s__then_its_question_shows_only_for_a_question', (_case, waiting, shown) => {
  expect(shownOf(questionOf(waiting))).toEqual(shown);
});
