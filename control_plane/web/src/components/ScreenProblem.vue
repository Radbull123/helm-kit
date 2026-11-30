<script setup lang="ts">
// Why a screen's own read failed, as a note; left out when the frame above already says that same sentence.
import { computed, inject } from 'vue';
import type { ApiProblem } from '../api/client';
import { problemSentence } from '../api/problems';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import Note from './Note.vue';
import Page from './Page.vue';

const props = defineProps<{ problem: ApiProblem | undefined }>();
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const sentence = computed(() => {
  if (!props.problem) return undefined;
  const own = problemSentence(props.problem);
  return own === frameSentence?.value ? undefined : own;
});
</script>

<template>
  <Page v-if="sentence"><Note>{{ sentence }}</Note></Page>
</template>
