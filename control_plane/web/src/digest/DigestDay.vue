<script setup lang="ts">
// One digest day as its view gives it: the file it was built into, the title, Helm's summary and four counts, then the day's parts.
import type { DigestDayView } from '../api/resources';
import Box from '../components/Box.vue';
import { CARD_LOOK, MONO_LOOK } from '../components/looks';
import DigestReport from './DigestReport.vue';

defineProps<{ view: DigestDayView }>();
const TILES = [
  { label: 'waits for your verdict', count: 'waits' },
  { label: 'decisions', count: 'decisions' },
  { label: 'open escalations', count: 'open_escalations' },
  { label: 'PRs merged', count: 'merges' },
] as const;
</script>

<template>
  <div :class="[MONO_LOOK, 'text-muted']">digest/{{ view.day }}.md · Daily digest</div>
  <h1>{{ view.title }}</h1>
  <Box v-if="view.summary !== null"><template #label>Summary</template>{{ view.summary }}</Box>
  <dl class="mt-3 grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-3.5">
    <div v-for="tile in TILES" :key="tile.label" :class="CARD_LOOK">
      <dt class="order-2 text-[12px] text-muted">{{ tile.label }}</dt>
      <dd class="m-0 text-[20px] font-semibold text-strong">{{ view.counts[tile.count] }}</dd>
    </div>
  </dl>
  <DigestReport :key="view.day" :view="view" />
</template>
