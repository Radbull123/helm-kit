// What the owner screens say when the API refuses: one sentence per refusal reason, each naming what to do next, written here and
// not by the server; the unlock sentences are the ones the server's unlock page wrote.
import type { ApiProblem } from '../api/client';
import { problemSentence } from '../api/problems';
import type { components } from '../api/types.gen';

/** The checks an owner route names when it refuses, as the generated document states them. */
export type RefusalReason = NonNullable<components['schemas']['Problem']['reason']>;
type GateReason = Exclude<RefusalReason, 'cli'>;

export const CODE_EXAMPLE = '7R2K-9DPA-M4QX-H1TB';
const SPENT_CODE_LINE = 'This code was used or has expired: run harness web unlock again.';
const RELOAD_LINE = 'The Control Plane could not read this request. Reload the page and try again.';
const NOTHING_WRITTEN_LINE = 'Nothing was written.';
export const NO_ANSWER_LINE = "The Control Plane did not answer, so nothing is known about this attempt. Open Waiting for you to see the item's state.";

function gateSentences(ownerOrigin: string): Readonly<Record<GateReason, string>> {
  const wrongPlace = `Owner actions work only on ${ownerOrigin}. Open the page there.`;
  return {
    host: wrongPlace,
    origin: wrongPlace,
    'fetch site': wrongPlace,
    'rate limit': 'Too many owner requests in a minute. Wait a minute and try again.',
    'content type': RELOAD_LINE,
    'length required': RELOAD_LINE,
    'too large': 'That is more than the Control Plane takes at once. Shorten your words and try again.',
    session: 'Your owner login has ended. Unlock again to go on.',
    form: 'The Control Plane could not read this form. Reload the page and try again.',
    csrf: "This page's owner token is out of date. Reload the page and try again.",
    confirm: 'This confirmation does not match the preview, or is older than 10 minutes. Preview again.',
    'confirm spent': "This confirmation was already used. Open Waiting for you to see the item's state.",
    malformed: `That is not an unlock code. A code has 16 letters and digits in four groups, like ${CODE_EXAMPLE}.`,
    forged: SPENT_CODE_LINE,
    expired: SPENT_CODE_LINE,
    used: SPENT_CODE_LINE,
    'login active': 'A login is already active. Lock it first, or wait until it ends.',
  };
}

// Owner actions are POSTs and are never retried: with no answer nothing is known, so the sentence says where to look.
export function refusalSentence(problem: ApiProblem, ownerOrigin: string): string {
  if (problem.kind === 'server-down') return NO_ANSWER_LINE;
  if (problem.kind !== 'refused' || problem.reason === undefined) return problemSentence(problem);
  if (problem.reason === 'cli') return `${problem.detail ?? ''} ${NOTHING_WRITTEN_LINE}`.trim();
  const sentences: Readonly<Record<string, string>> = gateSentences(ownerOrigin);
  const known = Object.hasOwn(sentences, problem.reason) ? sentences[problem.reason] : undefined;
  return known ?? problemSentence(problem);
}

/** The server pages' read-only line, word for word, so both doors say the same. */
export function readOnlyLine(envFile: string | null): string {
  return `Read-only. Answering here is off: it needs the owner-writes package and HELM_CONTROL_PLANE_ENCRYPTION_KEY in ${envFile ?? '.env'}.`;
}
