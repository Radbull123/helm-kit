<script setup lang="ts">
// One shape for every object: kind, id and priority; title; one context line; status and labels; one foot line
// (`.card`, `.ct`, `.sub`, `.kid`, `.prop`; the Python card() they replace is gone). Each row is drawn only when given; the default slot sits
// straight in the card, in ink, as the design book's swatches sit in it (`.swatch`).
import { computed } from 'vue';
import { recordPath, type RecordRef } from '../paths';
import { SQUARE_FOCUS_LOOK } from './looks';
import Pri from './Pri.vue';
import TextLink from './TextLink.vue';

const props = defineProps<{ kind?: string; record?: RecordRef; priority?: string | null; context?: string; foot?: string }>();
const PRIORITY_BADGES: readonly string[] = ['P0', 'P1', 'P2', 'P3'];
const ID_LOOK = `font-normal normal-case tracking-normal text-link no-underline hover:underline ${SQUARE_FOCUS_LOOK}`;
const ROW_LOOK = 'flex flex-wrap items-center gap-2 text-[13px] text-muted';
const badge = computed(() => (props.priority && PRIORITY_BADGES.includes(props.priority) ? props.priority : null));
</script>

<template>
  <article class="flex flex-col gap-[9px] rounded-xl border border-line bg-card px-4 py-3.5">
    <div v-if="kind || record" class="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[.06em] text-faint">
      <span v-if="kind" class="flex-none">{{ kind }}</span>
      <TextLink v-if="record" :to="recordPath(record)" :look="ID_LOOK" mono>{{ record.id }}</TextLink>
      <span v-if="badge" class="ml-auto"><Pri :priority="badge" /></span>
    </div>
    <div class="text-[15px] font-semibold leading-[1.35] text-strong"><slot name="title" /></div>
    <div v-if="context" class="-mt-1 text-[13px] text-muted">{{ context }}</div>
    <slot />
    <div v-if="$slots.chips" :class="ROW_LOOK"><slot name="chips" /></div>
    <div v-if="foot || $slots.foot" :class="ROW_LOOK"><slot name="foot">{{ foot }}</slot></div>
  </article>
</template>
