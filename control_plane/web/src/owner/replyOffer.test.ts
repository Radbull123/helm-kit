// @vitest-environment node
import { expect, test } from 'vitest';
import type { CliResult, ReplyTargetReply } from '../api/owner';
import { actionFields, replyOffer, shownRows, type ActionFields, type ReplyChoice, type ReplyOffer } from './replyOffer';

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

function previewed(statement: string, rest: Partial<CliResult> = {}, bottomLine = ''): CliResult {
  return { status: 'preview', records: [], commits: [], released: [], answered: [], echo: '', reason: '', rec_tag: '', current_rec_tag: '', current_status: '',
    refusal: '', preview: { statement, answer: '', bottom_line: bottomLine, files: ['decisions/D-T-9110.md'], source: `the owner via control plane; ${QUESTION_TAG}` }, ...rest };
}

const ASKED = ['You decide on', 'Send them by email.'];
const OPTION_B = 'The owner approved option B: Send them by email.';
const HELD = ['You decide on', 'Archive after a year.'];
const ANSWERS_IT = `→ answers Q-billing-9101 (${QUESTION_TAG})`;
const SAVED_BEFORE = '→ answers E-9101 / Q-billing-9101 (rec:0badcafe)';  // the escalation's tag, which the page no longer shows
const QUOTES_AN_ANSWER = `Not this. I said: B ${SAVED_BEFORE}: B. Send them by post.`;
const QUOTES_THIS_TAG = `Not this. I said: B ${ANSWERS_IT}: B. Send them by post.`;

test.each<[string, ReplyTargetReply, ReplyChoice, string, CliResult, readonly (readonly string[])[]]>([
  ['approves', OWNER_QUESTION, 'approve', '', previewed(`ok ${ANSWERS_IT}: Send them by email.`), [ASKED, ['Your answer', 'Yes, as the team recommends']]],
  ['approves an option by its letter', OWNER_QUESTION, 'approve', '', previewed(`ok ${ANSWERS_IT}: Send them by email.`, { answered: ['Q-billing-9105'] }, OPTION_B),
    [ASKED, ['Your answer', 'Yes, as the team recommends'], ['In short', OPTION_B], ['Answers', 'Q-billing-9105']]],
  ['answers in words', OWNER_QUESTION, 'answer', WORDS, previewed(`${WORDS} ${ANSWERS_IT}`), [ASKED, ['Your answer', WORDS]]],
  ['approves with other words left in the box', OWNER_QUESTION, 'approve', WORDS, previewed(`ok ${ANSWERS_IT}: Send them by email.`), [ASKED, ['Your answer', 'Yes, as the team recommends']]],
  ['answers in words that quote an answer to this text', OWNER_QUESTION, 'answer', QUOTES_THIS_TAG, previewed(`${QUOTES_THIS_TAG} ${ANSWERS_IT}`), [ASKED, ['Your answer', QUOTES_THIS_TAG]]],
  ['answers with an option\'s letter', OWNER_QUESTION, 'answer', 'B', previewed(`B ${ANSWERS_IT}: B. Send them by post.`), [ASKED, ['Your answer', 'B. Send them by post.']]],
  ['answers where the team recommends nothing', target({ recommends: false }), 'answer', WORDS, previewed(`${WORDS} ${ANSWERS_IT}`), [['Your answer', WORDS]]],
  ['finishes an option saved under an escalation', OWNER_QUESTION, 'answer', 'B', previewed(`B ${SAVED_BEFORE}: B. Send them by post.`), [['Your answer', 'B. Send them by post.']]],
  ['finishes words saved under an escalation', OWNER_QUESTION, 'answer', WORDS, previewed(`${WORDS} ${SAVED_BEFORE}`), [['Your answer', WORDS]]],
  ['finishes saved words that quote an earlier answer', OWNER_QUESTION, 'answer', QUOTES_AN_ANSWER, previewed(`${QUOTES_AN_ANSWER} ${SAVED_BEFORE}`), [['Your answer', QUOTES_AN_ANSWER]]],
  ['leaves a note', OWNER_QUESTION, 'partial', WORDS, previewed(''), [ASKED, ['Your note; the question stays open', WORDS]]],
  ['agrees to a held default', HELD_DEFAULT, 'ok', '', previewed('ok', { released: ['Q-billing-9105'] }), [HELD, ['Your verdict', 'Yes, as it stands'], ['Releases', 'Q-billing-9105']]],
  ['rejects', HELD_DEFAULT, 'no', WORDS, previewed(WORDS, { answered: ['Q-billing-9105'] }), [HELD, ['Your words replace it', WORDS], ['Answers', 'Q-billing-9105']]],
  ['narrows', HELD_DEFAULT, 'clarify', WORDS, previewed(WORDS), [HELD, ['Your narrower rule replaces it', WORDS]]],
  ['rejects in words that quote an earlier answer', HELD_DEFAULT, 'no', QUOTES_AN_ANSWER, previewed(QUOTES_AN_ANSWER), [HELD, ['Your words replace it', QUOTES_AN_ANSWER]]],
])('shownRows__when_the_owner_%s__then_the_rows_in_sight_say_what_he_decides_on_and_what_he_says', (_case, shown, choice, words, result, rows) => {
  expect(shownRows(shown, choice, words, result).map(({ name, value }) => [name, value])).toEqual(rows);
});
