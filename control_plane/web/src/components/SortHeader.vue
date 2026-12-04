<script setup lang="ts">
// A table heading; given an address it is a link that sorts its column, and the sorted column shows its arrow (`th.sorted`).
import { computed } from 'vue';
import type { SortDirection } from '../lists/sortChoice';
import TextLink from './TextLink.vue';

const props = withDefaults(defineProps<{ text: string; to?: string; direction?: SortDirection }>(), { to: undefined, direction: '' });
const ARROWS = { asc: '▲', desc: '▼' } as const;
const LINK_LOOK = 'text-inherit no-underline hover:underline';
const SORTED_LINK_LOOK = 'text-strong no-underline hover:underline';
const arrow = computed(() => (props.direction === '' ? '' : ARROWS[props.direction]));
</script>

<template>
  <th class="whitespace-nowrap border-b border-line px-3 py-2 text-left align-top text-[11px] font-semibold uppercase tracking-[.06em] text-faint">
    <TextLink v-if="to" :to="to" :look="arrow ? SORTED_LINK_LOOK : LINK_LOOK">{{ text }}<span v-if="arrow" class="ml-1">{{ arrow }}</span></TextLink>
    <template v-else>{{ text }}</template>
  </th>
</template>
