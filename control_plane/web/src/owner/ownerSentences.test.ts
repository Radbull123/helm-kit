// @vitest-environment node
import { expect, test } from 'vitest';
import type { ApiProblem } from '../api/client';
import { refusalSentence, type RefusalReason } from './ownerSentences';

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
  // The chat panel shows the server's own sentence; an owner screen falls back to the one any unknown refusal gets.
  'chat off': 'The Control Plane refused this request (403).',
  'conversation full': 'The Control Plane refused this request (403).',
  'turn running': 'The Control Plane refused this request (403).',
  'chat worker': 'The Control Plane refused this request (403).',
  'not written': 'The Control Plane refused this request (403).',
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
