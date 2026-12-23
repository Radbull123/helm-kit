// @vitest-environment node
import { expect, test } from 'vitest';
import type { ApiProblem } from './client';
import { firstProblem, problemSentence } from './problems';

const SERVER_DOWN: ApiProblem = { kind: 'server-down' };
const NOT_FOUND: ApiProblem = { kind: 'not-found' };
const REFUSED: ApiProblem = { kind: 'refused', status: 422 };

test.each<[string, readonly (ApiProblem | undefined)[], ApiProblem | undefined]>([
  ['none failed', [undefined, undefined], undefined],
  ['the second failed', [undefined, REFUSED], REFUSED],
  ['the first and the third failed', [SERVER_DOWN, undefined, NOT_FOUND], SERVER_DOWN],
])('firstProblem__when_%s__then_the_screen_says_the_first_failed_read_s_problem', (_case, problems, said) => {
  expect(firstProblem(problems)).toEqual(said);
});

test('problemSentence__when_a_refusal_carries_its_own_sentence__then_that_sentence_is_said', () => {
  const detail = 'harness cannot read the digest of 2026-11-06; run harness digest show --date 2026-11-06 to see why';

  expect(problemSentence({ kind: 'refused', status: 503, detail })).toBe(detail);
});
