<script setup lang="ts">
// One digest day as its view gives it: the file it was built into, the title, Helm's summary and four counts, then the day's parts.
import { useQueryClient } from '@tanstack/vue-query';
import { computed, shallowReactive } from 'vue';
import type { DigestDayView } from '../api/resources';
import Box from '../components/Box.vue';
import { CARD_LOOK, HEADING_COUNT_LOOK, MONO_LOOK } from '../components/looks';
import DigestReport from './DigestReport.vue';
import VerdictCard from './VerdictCard.vue';

const props = defineProps<{ view: DigestDayView }>();
const TILES = [
  { label: 'waits for your verdict', count: 'waits' },
  { label: 'decisions', count: 'decisions' },
  { label: 'open escalations', count: 'open_escalations' },
  { label: 'PRs merged', count: 'merges' },
] as const;
const queryClient = useQueryClient();
// A sent verdict keeps its card until it is written or may have been, so a refusal is not lost with a decision settled elsewhere.
const sentOnes = shallowReactive(new Map<string, DigestDayView['waiting'][number]>());
const cards = computed(() => [...props.view.waiting, ...[...sentOnes.values()].filter(({ id }) => !props.view.waiting.some((decision) => decision.id === id))]);

// A verdict can change the day, the day list and the top bar's count. Nothing waits for these reads, so a slow one holds no button.
function readAgain(id: string): void {
  sentOnes.delete(id);
  void queryClient.invalidateQueries();
}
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
  <section v-if="cards.length > 0">
    <h2>Needs your verdict<span v-if="view.waiting.length > 0" :class="HEADING_COUNT_LOOK">{{ view.waiting.length }}</span></h2>
    <div class="grid gap-3.5">
      <!-- Keyed by its decision, so a card that goes leaves its step and its words to no other card. -->
      <VerdictCard v-for="decision in cards" :key="decision.id" :decision="decision" @sent="sentOnes.set(decision.id, decision)"
        @settled="readAgain(decision.id)" />
    </div>
  </section>
  <DigestReport :key="view.day" :view="view" />
</template>
