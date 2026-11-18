<script setup lang="ts">
// A square button for an action that changes something; one primary per block, quiet for a step aside (stylesheet.py:31-35).
import { FOCUS_LOOK, type BtnLook } from './looks';

const props = withDefaults(defineProps<{ look?: BtnLook; type?: 'submit' | 'button'; name?: string; value?: string }>(),
  { look: 'plain', type: 'submit' });
const BTN_BASE = 'inline-block cursor-pointer whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-[13px] leading-[1.4] no-underline '
  + 'hover:no-underline aria-disabled:pointer-events-none aria-disabled:opacity-35';
const BTN_LOOKS: Readonly<Record<BtnLook, string>> = {
  plain: 'border-line bg-raised font-semibold text-ink hover:border-faint',
  primary: 'border-accent-solid bg-accent-solid font-semibold text-on-solid',
  quiet: 'border-transparent bg-transparent font-medium text-muted hover:bg-hover',
};
</script>

<template>
  <button :type="props.type" :name="name" :value="value" :class="[BTN_BASE, BTN_LOOKS[props.look], FOCUS_LOOK]"><slot /></button>
</template>
