<script setup lang="ts">
// The priority badge: solid red for P0, tints for P1 and P2, grey otherwise (`.pri`).
import { computed } from 'vue';
import { PRI_DEFAULT_LOOK, PRI_LOOKS } from './looks';

const props = defineProps<{ priority: string | null }>();
const PRI_BASE = 'inline-block h-[19px] w-7 flex-none rounded-[5px] text-center text-[11px] font-bold leading-[19px]';
const look = computed(() => (props.priority ? PRI_LOOKS[props.priority] : undefined) ?? PRI_DEFAULT_LOOK);
</script>

<template>
  <span :class="[PRI_BASE, look]">{{ priority || '–' }}</span>
</template>
