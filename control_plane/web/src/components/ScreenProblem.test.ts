// A screen's own failed read as a note, which the frame's identical sentence makes redundant.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { computed } from 'vue';
import { problemSentence } from '../api/problems';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import ScreenProblem from './ScreenProblem.vue';

const SERVER_DOWN = { kind: 'server-down' } as const;

test.each<[string, string | undefined, string]>([
  ['the frame says something else', problemSentence({ kind: 'not-found' }), problemSentence(SERVER_DOWN)],
  ['the frame says the same sentence', problemSentence(SERVER_DOWN), ''],
])('screenProblem__when_%s__then_its_sentence_is_shown_only_if_the_frame_has_not_said_it', (_case, frameSentence, noteText) => {
  const wrapper = mount(ScreenProblem, {
    props: { problem: SERVER_DOWN },
    global: { provide: { [FRAME_PROBLEM_SENTENCE as symbol]: computed(() => frameSentence) } },
  });

  expect(wrapper.text()).toBe(noteText);
});
