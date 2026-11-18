<script setup lang="ts">
// A label: grey, or one of four solid hues (stylesheet.py:58-59).
import type { LabelHue } from './looks';

const props = withDefaults(defineProps<{ text: string; hue?: LabelHue }>(), { hue: 'plain' });
const LABEL_BASE = 'whitespace-nowrap rounded-md px-[9px] py-px text-[12px] font-semibold';
const LABEL_LOOKS: Readonly<Record<LabelHue, string>> = {
  plain: 'bg-raised text-muted',
  purple: 'bg-s-purple text-on-solid',
  green: 'bg-s-green text-on-solid',
  blue: 'bg-s-blue text-on-solid',
  red: 'bg-s-red text-on-solid',
};
</script>

<template>
  <span :class="[LABEL_BASE, LABEL_LOOKS[props.hue]]">{{ text }}</span>
</template>
