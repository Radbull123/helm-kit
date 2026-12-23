<script setup lang="ts">
// The last part of a record's page: its history, oldest first, with the older entries a press away.
import { computed, inject } from 'vue';
import type { RecordReply } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, HEADING_COUNT_LOOK, ROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import { useThread } from '../composables/useThread';
import { readTime } from '../frame';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { RECORD_COLLECTIONS } from '../paths';

const props = defineProps<{ record: Pick<RecordReply, 'id' | 'kind'> }>();
const COMMENTS_UNREAD = 'The comments could not be read. Reload the page to try again.';
const OLDER_LOOK = `mt-2 ${BTN_BASE} ${BTN_LOOKS.plain}`;
// The screen keys this part by the record's id, so one instance reads one record.
const { entries, total, problem, hasOlder, loadOlder } = useThread(RECORD_COLLECTIONS[props.record.kind], props.record.id);
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const problemLine = computed(() => (problem.value?.kind === 'server-down'
  ? unlessFrameSays(problem.value, frameSentence?.value)
  : problem.value && COMMENTS_UNREAD));
</script>

<template>
  <section aria-label="Comments">
    <h2>Comments<span v-if="total !== undefined" :class="HEADING_COUNT_LOOK">{{ total }}</span></h2>
    <Note v-if="problemLine">{{ problemLine }}</Note>
    <Note v-if="total === 0 && !problem">No comments yet.</Note>
    <button v-if="hasOlder" type="button" :class="OLDER_LOOK" @click="loadOlder">Older</button>
    <article v-for="entry in entries" :key="entry.id" class="mt-3">
      <div :class="ROW_LOOK">
        <span>{{ entry.author.label }}</span>
        <span v-if="entry.author.kind === 'session'">session</span>
        <span v-if="entry.entry_kind !== 'comment'">{{ entry.entry_kind }}</span>
        <span>{{ readTime(entry.at) }}</span>
      </div>
      <p class="mt-1 max-w-[76ch] whitespace-pre-wrap wrap-anywhere">{{ entry.text }}</p>
    </article>
  </section>
</template>
