// What the frame says when the API gave no view: one sentence per problem, as control_plane/README.md quotes them.
import type { ApiError } from './client';

const PROBLEM_SENTENCES = {
  'server-down': "The Control Plane's server is not answering. Showing what was last read.",
  stale: 'The Control Plane was upgraded. Reload the page.',
  'not-found': 'The Control Plane has nothing at this address.',
  off: 'Answering here is off: this Control Plane has no owner key.',
} as const;

const REFUSED_PREFIX = 'refused: ';  // an owner refusal names itself; the sentence names it once

function refusedSentence(reason: string): string {
  const own = reason.startsWith(REFUSED_PREFIX) ? reason.slice(REFUSED_PREFIX.length) : reason;
  return `The Control Plane refused this request: ${own}.`;  // a template, not String.replace, so a `$&` in the reason stays text
}

export function problemSentence(problem: ApiError): string {
  switch (problem.kind) {
    case 'server-down':
    case 'stale':
    case 'not-found':
    case 'off':
      return PROBLEM_SENTENCES[problem.kind];
    case 'refused':
      return refusedSentence(problem.reason);
    default:
      return assertNever(problem);
  }
}

function assertNever(problem: never): never {
  throw new Error(`a problem with no sentence: ${JSON.stringify(problem)}`);
}
