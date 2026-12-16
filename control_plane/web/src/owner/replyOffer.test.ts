// @vitest-environment node
import { expect, test } from 'vitest';
import type { ReplyTargetReply } from '../api/owner';
import type { RecordSummary } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { entry, record } from '../waiting/waitingFixtures';
import { actionFields, ownerDecides, replyOffer, type ActionFields, type ReplyChoice, type ReplyOffer } from './replyOffer';

const WORDS = 'Send them by post.';
const QUESTION_TAG = 'rec:4e9a21ef';
const HELD_TAG = 'rec:0c1d2e3f';

function target(overrides: Partial<ReplyTargetReply>): ReplyTargetReply {
  return {
    type: 'owner-question', id: 'Q-billing-9101', bound_id: 'Q-billing-9101', bound_kind: 'question', bound_section: 'What the team would do',
    bound_text: 'Send them by email.', rec_tag: QUESTION_TAG, digest_day: null, recommends: true, verdict: false, ...overrides,
  };
}

const OWNER_QUESTION = target({});
// An escalation is shown as its question but bound to the escalation record: an answer is on the question shown, not the bound id.
const ESCALATION = target({ type: 'escalation', id: 'Q-billing-9103', bound_id: 'E-9103', bound_kind: 'escalation', bound_section: 'Escalation' });
// A held default shows the question and binds the decision it holds: a verdict is on the decision.
const HELD_DEFAULT = target({ type: 'held-default', id: 'Q-billing-9105', bound_id: 'D-T-9105', bound_kind: 'decision', bound_section: 'Decision',
  bound_text: 'Archive after a year.', rec_tag: HELD_TAG, digest_day: '2026-11-05', verdict: true });
const LISTED_DECISION = target({ type: 'decision', id: 'D-T-9102', bound_id: 'D-T-9102', bound_kind: 'decision', bound_section: 'Decision',
  rec_tag: 'rec:dd0a9124', digest_day: '2026-11-05', verdict: true });

test.each<[string, ReplyTargetReply, ReplyOffer]>([
  ['a target with no bound text', target({ ...LISTED_DECISION, rec_tag: 'rec:none', digest_day: null }), { open: false, reason: 'no-bound-text' }],
  ['a decision no digest lists yet', target({ ...LISTED_DECISION, digest_day: null }), { open: false, reason: 'not-open' }],
  ['a listed decision the team recommends', LISTED_DECISION, { open: true, approve: 'ok', own: ['no', 'clarify'] }],
  ['an owner question the team recommends', OWNER_QUESTION, { open: true, approve: 'approve', own: ['answer', 'partial'] }],
  ['an owner question with no recommendation', target({ recommends: false }), { open: true, approve: null, own: ['answer', 'partial'] }],
])('replyOffer__when_the_target_is_%s__then_it_offers_only_what_the_server_takes', (_case, shown, offer) => {
  expect(replyOffer(shown)).toStrictEqual(offer);
});

test.each<[ReplyChoice, ReplyTargetReply, ActionFields]>([
  ['approve', ESCALATION, { kind: 'answer', question_id: 'Q-billing-9103', mode: 'approve', rec_tag: QUESTION_TAG }],
  ['answer', ESCALATION, { kind: 'answer', question_id: 'Q-billing-9103', mode: 'answer', rec_tag: QUESTION_TAG, words: WORDS }],
  ['partial', ESCALATION, { kind: 'answer', question_id: 'Q-billing-9103', mode: 'partial', rec_tag: QUESTION_TAG, words: WORDS }],
  ['ok', HELD_DEFAULT, { kind: 'verdict', decision_id: 'D-T-9105', verdict: 'ok', rec_tag: HELD_TAG }],
  ['no', HELD_DEFAULT, { kind: 'verdict', decision_id: 'D-T-9105', verdict: 'no', rec_tag: HELD_TAG, words: WORDS }],
  ['clarify', HELD_DEFAULT, { kind: 'verdict', decision_id: 'D-T-9105', verdict: 'clarify', rec_tag: HELD_TAG, words: WORDS }],
])('actionFields__when_the_owner_chooses_%s__then_it_posts_exactly_the_server_s_fields', (choice, shown, fields) => {
  expect(actionFields(shown, choice, WORDS)).toStrictEqual(fields);
});

// Written by hand from services/waiting.py's owner_target: a waiting item shows or binds the record, else an open question.
const HELD_DECISION = reply('decision', {}, { id: 'D-T-9105', status: 'pending-review' });
const WAITING = [
  entry('escalation', record('escalation', 'E-9103')),
  entry('held-default', record('question', 'Q-billing-9105'),
    { bound: { id: HELD_DECISION.id, kind: 'decision' }, held_answer: HELD_DECISION, bound_section: 'Decision', verdict: true }),
];

test.each<[string, RecordSummary, boolean]>([
  ['shown by a waiting item', record('escalation', 'E-9103'), true],
  ["bound by a waiting item, as a held default's decision", HELD_DECISION, true],
  ['an open question no waiting item shows', reply('question', {}, { id: 'Q-billing-9102', status: 'open' }), true],
  ['an answered question', reply('question', {}, { id: 'Q-billing-9103', status: 'answered' }), false],
  ['an open escalation no waiting item shows', reply('escalation', {}, { id: 'E-9104', status: 'open' }), false],
])('ownerDecides__when_the_record_is_%s__then_it_follows_the_server_s_rule', (_case, shown, decides) => {
  expect(ownerDecides(shown, WAITING)).toBe(decides);
});
