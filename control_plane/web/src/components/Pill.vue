<script setup lang="ts">
// A status always looks the same: on the board, in tables, on a record and in the inbox (`.pill`).
import { computed } from 'vue';
import { PILL_DEFAULT_LOOK, PILL_LOOKS } from './looks';

const props = defineProps<{ status: string }>();
const PILL_BASE = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-md py-0.5 pr-[9px] pl-[7px] text-[11px] font-bold uppercase leading-[18px] tracking-[.04em] '
  + 'before:size-[9px] before:flex-none before:rounded-full before:border-2 before:border-current';
const look = computed(() => PILL_LOOKS[props.status] ?? PILL_DEFAULT_LOOK);
const text = computed(() => props.status.replaceAll('_', ' ').replaceAll('-', ' ') || 'no status');
</script>

<template>
  <span :class="[PILL_BASE, look]">{{ text }}</span>
</template>
