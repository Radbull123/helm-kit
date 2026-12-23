// What the screen says when a read gave no reply: one sentence per problem, written here unless a refusal carries the server's own.
import type { ApiProblem } from './client';

const SERVER_DOWN_SENTENCE = "The Control Plane's server is not answering. Showing what was last read.";
const NOT_FOUND_SENTENCE = 'The Control Plane has nothing at this address.';

export function problemSentence(problem: ApiProblem): string {
  switch (problem.kind) {
    case 'server-down':
      return SERVER_DOWN_SENTENCE;
    case 'not-found':
      return NOT_FOUND_SENTENCE;
    case 'refused':
      // An owner refusal has a reason, which ownerSentences words; one with no reason may carry the server's own sentence.
      if (problem.reason === undefined && problem.detail !== undefined) return problem.detail;
      return `The Control Plane refused this request (${problem.status}).`;
    default:
      return assertNever(problem);
  }
}

function assertNever(problem: never): never {
  throw new Error(`a problem with no sentence: ${JSON.stringify(problem)}`);
}

/** What a screen with several reads says: the first failed read's problem, in the order the screen lists its reads. */
export function firstProblem(problems: readonly (ApiProblem | undefined)[]): ApiProblem | undefined {
  return problems.find((problem) => problem !== undefined);
}
