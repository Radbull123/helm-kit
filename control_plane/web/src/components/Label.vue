<script setup lang="ts">
// A label: grey, or one of four solid hues (`.label`).
import { LABEL_LOOKS, type LabelHue } from './looks';

const props = withDefaults(defineProps<{ text: string; hue?: LabelHue }>(), { hue: 'plain' });
const LABEL_BASE = 'whitespace-nowrap rounded-md px-[9px] py-px text-[12px] font-semibold';
</script>

<template>
  <span :class="[LABEL_BASE, LABEL_LOOKS[props.hue]]">{{ text }}</span>
</template>
