import { expect, test } from 'vitest';
import type { ApiError } from './client';
import { problemSentence } from './problems';

// The sentences control_plane/README.md quotes, written out here rather than imported, so a changed sentence shows.
test.each<[string, ApiError, string]>([
  ['not-found', { kind: 'not-found' }, 'The Control Plane has nothing at this address.'],
  ['off', { kind: 'off' }, 'Answering here is off: this Control Plane has no owner key.'],
  ['refused, by an owner check that names itself', { kind: 'refused', reason: 'refused: csrf' }, 'The Control Plane refused this request: csrf.'],
  ['refused', { kind: 'refused', reason: 'forbidden host' }, 'The Control Plane refused this request: forbidden host.'],
  ['refused, with a reason that reads like a replacement pattern', { kind: 'refused', reason: 'host $& is $$ foreign' },
    'The Control Plane refused this request: host $& is $$ foreign.'],
  ['server-down', { kind: 'server-down' }, "The Control Plane's server is not answering. Showing what was last read."],
  ['stale', { kind: 'stale' }, 'The Control Plane was upgraded. Reload the page.'],
])('problemSentence__when_the_api_gave_%s__then_the_frame_says_the_readme_sentence', (_kind, problem, sentence) => {
  expect(problemSentence(problem)).toBe(sentence);
});
