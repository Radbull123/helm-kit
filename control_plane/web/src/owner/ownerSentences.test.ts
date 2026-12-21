// @vitest-environment node
import { expect, test } from 'vitest';
import type { ApiProblem, ReplyResult } from '../api/client';
import type { CliResult, StatusMove } from '../api/owner';
import { MOVE_UNKNOWN_LINE, moveLine, refusalSentence, type RefusalReason } from './ownerSentences';
import { WRITTEN_CHANGE } from './screenRuns';

const OWNER_ORIGIN = 'http://helm-cp.localhost:18800';
const CLI_REASON = 'D-T-9102 changed after the page showed it';
// The words each reason's sentence must carry: the next step it names, written out by hand. A reason the API adds without a row
// here stops vue-tsc.
const NEXT_STEP: Readonly<Record<RefusalReason, string>> = {
  host: OWNER_ORIGIN, origin: OWNER_ORIGIN, 'fetch site': OWNER_ORIGIN, 'rate limit': 'Wait a minute', 'content type': 'Reload the page',
  'length required': 'Reload the page', 'too large': 'Shorten your words', session: 'Unlock again', form: 'Reload the page',
  csrf: 'Reload the page', confirm: 'Preview again', 'confirm spent': "this item's page", malformed: 'four groups',
  forged: 'used or has expired', expired: 'used or has expired', used: 'used or has expired', 'login active': 'Lock it first',
  cli: `${CLI_REASON} Nothing was written.`,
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

const MOVE: StatusMove = { module: 'billing', feature_id: 'BIL-9201', from_status: 'in_progress', to: 'done' };

function refusedMove(status: number, members: { reason: string; detail?: string; refusal?: string; currentStatus?: string }): ReplyResult<CliResult> {
  return { ok: false, problem: { kind: 'refused', status, ...members } };
}

// What each line must carry, written out by hand; the whole sentence is the file's to word.
test.each<[string, ReplyResult<CliResult>, string, boolean]>([
  ['as written', { ok: true, value: WRITTEN_CHANGE }, 'BIL-9201 moved from in progress to done', false],
  ['as stopped', { ok: true, value: { ...WRITTEN_CHANGE, status: 'stopped' } }, MOVE_UNKNOWN_LINE, true],
  ['with no answer', { ok: false, problem: { kind: 'server-down' } }, MOVE_UNKNOWN_LINE, true],
  ['refused as stale', refusedMove(409, { reason: 'cli', detail: 'x', refusal: 'stale', currentStatus: 'blocked' }), 'BIL-9201 is now blocked', true],
  ['refused as busy', refusedMove(409, { reason: 'cli', detail: 'x', refusal: 'busy', currentStatus: 'in_progress' }), 'Try again', true],
  ['refused by the CLI for another reason', refusedMove(409, { reason: 'cli', detail: 'billing has no feature BIL-9201', refusal: 'other' }),
    'billing has no feature BIL-9201', true],
  ['refused because the login ended', refusedMove(403, { reason: 'session' }), 'Unlock again', true],
])('moveLine__when_a_move_settles_%s__then_its_line_says_what_happened_to_it', (_case, outcome, carries, alert) => {
  const line = moveLine(MOVE, outcome, OWNER_ORIGIN);
  expect({ carried: line.text.includes(carries), alert: line.alert }).toEqual({ carried: true, alert });
});
