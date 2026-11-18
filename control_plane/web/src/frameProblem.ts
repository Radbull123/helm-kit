// What the frame already says about a failed read, so a screen whose own read failed the same way does not say it twice.
import type { ComputedRef, InjectionKey } from 'vue';

export const FRAME_PROBLEM_SENTENCE: InjectionKey<ComputedRef<string | undefined>> = Symbol('frameProblemSentence');
