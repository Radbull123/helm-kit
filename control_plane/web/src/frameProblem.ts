// What the frame already says about a failed read, so a screen whose own read failed the same way does not say it twice.
import type { ComputedRef, InjectionKey } from 'vue';
import type { ApiProblem } from './api/client';
import { problemSentence } from './api/problems';

export const FRAME_PROBLEM_SENTENCE: InjectionKey<ComputedRef<string | undefined>> = Symbol('frameProblemSentence');

/** The problem's sentence, or nothing when there is no problem or the frame already says that sentence. */
export function unlessFrameSays(problem: ApiProblem | undefined, frameSentence: string | undefined): string | undefined {
  if (problem === undefined) return undefined;
  const own = problemSentence(problem);
  return own === frameSentence ? undefined : own;
}
