<script setup lang="ts">
// A table heading; a link when its column sorts, and the sorted one bright with its arrow (`th a`, `th.sorted`; `sort_header` in components.py).
import { SQUARE_FOCUS_LOOK, type SortDirection } from './looks';
import TextLink from './TextLink.vue';

defineProps<{ text: string; to?: string; direction?: SortDirection }>();
const SORT_ARROWS: Readonly<Record<SortDirection, string>> = { asc: '▲', desc: '▼' };
const UNSORTED_LOOK = `text-inherit no-underline hover:underline ${SQUARE_FOCUS_LOOK}`;
const SORTED_LOOK = `text-strong no-underline hover:underline ${SQUARE_FOCUS_LOOK}`;
</script>

<template>
  <th class="whitespace-nowrap border-b border-line px-3 py-2 text-left align-top text-[11px] font-semibold uppercase tracking-[.06em] text-faint">
    <TextLink v-if="to" :to="to" :look="direction ? SORTED_LOOK : UNSORTED_LOOK">{{ text }}<span v-if="direction" class="ml-1">{{ SORT_ARROWS[direction] }}</span></TextLink>
    <template v-else>{{ text }}</template>
  </th>
</template>
