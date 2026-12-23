<script setup lang="ts">
// One lane of the day's moved tasks: each task's name, its move, the PRs merged for it and what comes next on it.
import { MONO_LOOK, ROW_LOOK, SECTION_HEADING_LOOK } from '../components/looks';
import TextLink from '../components/TextLink.vue';
import type { LaneRow } from './digestView';

defineProps<{ name: string; rows: readonly LaneRow[] }>();
</script>

<template>
  <section>
    <h3 :class="SECTION_HEADING_LOOK">{{ name }}</h3>
    <p v-if="rows.length === 0" class="text-muted">none</p>
    <ul v-else>
      <li v-for="row in rows" :key="row.line" class="py-2 wrap-anywhere">
        <div v-if="row.task" class="text-strong">{{ row.task.title }}</div>
        <div :class="ROW_LOOK">
          <span :class="MONO_LOOK">{{ row.line }}</span>
          <TextLink v-for="(merge, position) in row.task?.merges" :key="position" :to="merge.url" external>#{{ merge.number }}</TextLink>
        </div>
        <div v-if="row.task && row.task.next !== null" class="text-[13px]">Next: {{ row.task.next }}</div>
      </li>
    </ul>
  </section>
</template>
