// @vitest-environment node
import { expect, test } from 'vitest';
import type { ApiProblem, ReplyResult } from '../api/client';
import type { ChecklistClick, CliResult, StatusMove } from '../api/owner';
import { checklistLine, commentLine, moveLine, refusalSentence, replyOutcome, VERDICT_WORDS, type RefusalReason, type ReplyOutcome } from './ownerSentences';
import type { ReplyChoice } from './replyOffer';

const OWNER_ORIGIN = 'http://helm-cp.localhost:18800';
const CLI_REASON = 'harness web is not taking owner writes now, so nothing was sent; start harness web and try again';
// The words each reason's sentence must carry: the next step it names, written out by hand. A reason the API adds without a row
// here stops vue-tsc.
const NEXT_STEP: Readonly<Record<RefusalReason, string>> = {
  host: OWNER_ORIGIN, origin: OWNER_ORIGIN, 'fetch site': OWNER_ORIGIN, 'rate limit': 'Wait a minute', 'content type': 'Reload the page',
  'length required': 'Reload the page', 'too large': 'Shorten your words', session: 'Unlock again', form: 'Reload the page',
  csrf: 'you do not need to reload', confirm: 'Preview again', 'confirm spent': "this item's page", malformed: 'four groups',
  forged: 'used or has expired', expired: 'used or has expired', used: 'used or has expired', 'login active': 'Lock it first',
  cli: `${CLI_REASON}. Nothing was written.`,
  // A chat refusal is the server's own sentence, as sent.
  'chat not open': CLI_REASON,
  'conversation full': CLI_REASON,
  'turn running': CLI_REASON,
  'chat worker': CLI_REASON,
  'not written': CLI_REASON,
};

test.each<[string, string]>([
  ...Object.entries(NEXT_STEP),
  ['a reason this screen does not know', 'The Control Plane refused this request (403).'],
])('refusalSentence__when_the_api_refuses_for_%s__then_the_sentence_names_the_next_step', (reason, words) => {
  const problem: ApiProblem = { kind: 'refused', status: 403, reason, detail: CLI_REASON };
  expect(refusalSentence(problem, OWNER_ORIGIN)).toContain(words);
});

test('refusalSentence__when_the_api_does_not_answer__then_the_sentence_says_nothing_is_known_about_the_attempt', () => {
  expect(refusalSentence({ kind: 'server-down' }, OWNER_ORIGIN)).toContain('nothing is known');
});

// The CLI's and the runner's own reasons, word for word, and what the page makes of each.
test.each<[string, string, string]>([
  ['ends its own sentence', 'D-T-9102 is active.', 'D-T-9102 is active. Nothing was written.'],
  ['says that nothing is known', 'the harness CLI ended without a readable result; nothing is known about this attempt, tell Helm',
    'the harness CLI ended without a readable result; nothing is known about this attempt, tell Helm.'],
  ['says that nothing was written', 'git failed before the verdict was written: git exited with 128; nothing was written; send it again once git answers',
    'git failed before the verdict was written: git exited with 128; nothing was written; send it again once git answers.'],
  ['says that the command did not finish in time', 'the harness CLI did not finish in time; tell Helm', 'the harness CLI did not finish in time; tell Helm.'],
  ['says that the text changed', 'D-T-9102 changed after the page showed it: you saw rec:dd0a9124; it is now rec:51ab66d6. Reload and read it again',
    'The text you reply to changed after this page was opened, so nothing was written. '
    + 'Send your reply again: you see the new text before anything is recorded.'],
])('refusalSentence__when_the_cli_s_reason_%s__then_the_page_says_once_and_truly_what_became_of_the_reply', (_case, reason, sentence) => {
  expect(refusalSentence({ kind: 'refused', status: 409, reason: 'cli', detail: reason }, OWNER_ORIGIN)).toBe(sentence);
});

test('verdictWords__when_ask_to_clarify_is_offered__then_the_hint_says_the_words_replace_the_decision', () => {
  expect(VERDICT_WORDS.hint).toContain('narrower decision that replaces this one; it is not a question to the team');
});

const MOVE: StatusMove = { module: 'billing', feature_id: 'BIL-9201', from_status: 'in_progress', to: 'done' };

function refusedMove(status: number, members: { reason: string; detail?: string; refusal?: string }): ReplyResult<CliResult> {
  return { ok: false, problem: { kind: 'refused', status, ...members } };
}

// What each line must carry, written out by hand; the whole sentence is the file's to word.
test.each<[string, ReplyResult<CliResult>, string, boolean]>([
  ['with no answer', { ok: false, problem: { kind: 'server-down' } }, 'may have landed. Reload the page', true],
  ['refused by the CLI for another reason', refusedMove(409, { reason: 'cli', detail: 'billing has no feature BIL-9201', refusal: 'other' }),
    'billing has no feature BIL-9201', true],
  ['refused because the login ended', refusedMove(403, { reason: 'session' }), 'Unlock again', true],
])('moveLine__when_a_move_settles_%s__then_its_line_says_what_happened_to_it', (_case, outcome, carries, alert) => {
  const line = moveLine(MOVE, outcome, OWNER_ORIGIN);
  expect({ carried: line.text.includes(carries), alert: line.alert }).toEqual({ carried: true, alert });
});

// The real CLI's reply when git failed after its status commit may have landed, word for word.
const STATUS_MAY_BE_WRITTEN = "the status commit failed: git commit exited with -9; the memory's head moved, so the status may be written; "
  + 'reload the page to see the status now';

test('moveLine__when_the_cli_says_the_status_may_be_written__then_its_line_never_says_nothing_was_written', () => {
  const line = moveLine(MOVE, refusedMove(409, { reason: 'cli', detail: STATUS_MAY_BE_WRITTEN, refusal: 'other' }), OWNER_ORIGIN);
  expect({ mayBeWritten: line.text.includes('the status may be written'), nothingWritten: line.text.includes('Nothing was written'), alert: line.alert })
    .toEqual({ mayBeWritten: true, nothingWritten: false, alert: true });
});

function answered(status: CliResult['status']): ReplyResult<CliResult> {
  return { ok: true, value: { status, records: [], commits: [], released: [], answered: [], echo: '', reason: '', rec_tag: '', current_rec_tag: '',
    current_status: '', refusal: '', preview: null } };
}

// Each line's own words, and whether it says that nothing was written: only a refusal may say so.
test.each<[string, ReplyResult<CliResult>, string, boolean]>([
  ['written', answered('written'), 'is written.', false],
  ['stopped half-way', answered('stopped'), 'may have been written', false],
  ['with no answer', { ok: false, problem: { kind: 'server-down' } }, 'may have been written', false],
  ['refused as busy', refusedMove(409, { reason: 'cli', refusal: 'busy', detail: 'x' }), 'Try again', true],
  ['refused for another reason', refusedMove(409, { reason: 'cli', refusal: 'other', detail: 'no record BIL-9201' }), 'no record BIL-9201', true],
  ['refused, though its commit may have landed', refusedMove(409, { reason: 'cli', refusal: 'other', detail: 'git exited with -9; the comment may be written' }),
    'may have been written', false],
])('commentLine__when_a_comment_settles_%s__then_its_line_says_what_happened_to_it', (_case, outcome, carries, nothingWritten) => {
  const line = commentLine(outcome, OWNER_ORIGIN);
  expect({ carried: line.includes(carries), nothingWritten: line.includes('Nothing was written.') }).toEqual({ carried: true, nothingWritten });
});

const APPROVE: ChecklistClick = { kind: 'approve', module: 'billing', feature_id: 'BIL-9201', item_id: 'AC-BIL-9303', tag: 't1f0c9a7e' };

test.each<[string, ReplyResult<CliResult>, string]>([
  ['refused as stale, with a reason that reads as busy', refusedMove(409, { reason: 'cli', refusal: 'stale', detail: 'roadmap.json was being written' }),
    'AC-BIL-9303 is no longer as this page showed it'],
  ['refused for another reason', refusedMove(409, { reason: 'cli', refusal: 'other', detail: 'BIL-9201 is done' }), 'BIL-9201 is done'],
])('checklistLine__when_a_click_settles_%s__then_its_line_says_what_happened_to_it', (_case, outcome, carries) => {
  const line = checklistLine(APPROVE, outcome, OWNER_ORIGIN);
  expect([line.includes(carries), line.includes('Nothing was written.')]).toEqual([true, true]);
});

const NEW_DECISION = 'D-T-9110';

function reply(status: CliResult['status'], ...steps: readonly string[]): ReplyResult<CliResult> {
  const result = answered(status);
  if (!result.ok) return result;
  return { ok: true, value: { ...result.value, records: steps.map((step) => ({ step, id: step === 'claim' ? 'Q-billing-9101' : NEW_DECISION, commit: 'c0ffee1' })) } };
}

// carries: what the sentence must say, written out by hand from what `harness owner` did in that case.
test.each<[string, ReplyChoice, ReplyResult<CliResult>, ReplyOutcome['heading'], string, string | undefined, boolean]>([
  ['an answer was written', 'answer', reply('written', 'claim', 'decide', 'answer'), 'Recorded', 'the question is closed', NEW_DECISION, false],
  ['a note was written', 'partial', reply('written', 'claim', 'partial'), 'Recorded', 'the question stays open', undefined, false],
  ['an ok was written', 'ok', reply('written', 'verdict'), 'Recorded', 'now in force', NEW_DECISION, false],
  ['a no was written', 'no', reply('written', 'verdict'), 'Recorded', 'the old one is revoked', NEW_DECISION, false],
  ['a narrower rule was written', 'clarify', reply('written', 'verdict'), 'Recorded', 'it replaces the old one', NEW_DECISION, false],
  ['an answer stopped after its decision', 'answer', reply('stopped', 'claim', 'decide'), 'Not finished', 'Do not answer it again', NEW_DECISION, false],
  ['an answer stopped after its claim', 'answer', reply('stopped', 'claim'), 'Not finished', 'is not recorded', undefined, true],
  ['the CLI gave no readable result', 'ok', reply('stopped'), 'Outcome unknown', 'it is not known whether this was recorded', undefined, false],
  ['the server crashed', 'ok', { ok: false, problem: { kind: 'refused', status: 500 } }, 'Outcome unknown', 'nothing is known', undefined, false],
  ['the CLI refused, though its commit may have landed', 'ok', refusedMove(409, { reason: 'cli', detail: 'git exited with -9; the verdict may be written' }),
    'Outcome unknown', 'the verdict may be written', undefined, false],
  ['the CLI refused', 'ok', refusedMove(409, { reason: 'cli', detail: CLI_REASON }), 'Not written', 'Nothing was written.', undefined, true],
])('replyOutcome__when_%s__then_it_says_what_the_cli_did_and_whether_to_send_again', (_case, choice, sent, heading, carries, decision, again) => {
  const said = replyOutcome(choice, sent, OWNER_ORIGIN);
  expect({ ...said, sentence: said.sentence.includes(carries) }).toEqual({ heading, sentence: true, decision, again });
});
