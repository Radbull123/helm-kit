<script setup lang="ts">
// The priority badge: solid red for P0, tints for P1 and P2, grey otherwise (stylesheet.py:56-57).
import { computed } from 'vue';

const props = defineProps<{ priority: string | null }>();
const PRI_BASE = 'inline-block h-[19px] w-7 flex-none rounded-[5px] text-center text-[11px] font-bold leading-[19px]';
const PRI_DEFAULT_LOOK = 'bg-raised text-muted';
const PRI_LOOKS: Readonly<Record<string, string>> = {
  P0: 'bg-s-red text-on-solid',
  P1: 'bg-t-red text-s-red',
  P2: 'bg-t-amber text-s-amber',
};
const look = computed(() => (props.priority ? PRI_LOOKS[props.priority] : undefined) ?? PRI_DEFAULT_LOOK);
</script>

<template>
  <span :class="[PRI_BASE, look]">{{ priority || '–' }}</span>
</template>
