<script setup lang="ts">
// Why a screen's own read failed, as a note; left out when the frame above already says that same sentence.
import { computed, inject } from 'vue';
import type { ApiError } from '../api/client';
import { problemSentence } from '../api/problems';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import Note from './Note.vue';
import Page from './Page.vue';

// `bare` drops the Page around the note, for the design book, whose own page already holds it.
const props = defineProps<{ error: ApiError | undefined; bare?: boolean }>();
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const sentence = computed(() => {
  if (!props.error) return undefined;
  const own = problemSentence(props.error);
  return own === frameSentence?.value ? undefined : own;
});
</script>

<template>
  <component :is="bare ? 'div' : Page" v-if="sentence"><Note>{{ sentence }}</Note></component>
</template>
