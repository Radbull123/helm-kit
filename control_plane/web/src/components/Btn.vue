<script setup lang="ts">
// A square button for an action that changes something; one primary per block, quiet for a step aside (stylesheet.py:31-35).
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, type BtnLook } from './looks';

const props = withDefaults(defineProps<{ look?: BtnLook; type?: 'submit' | 'button'; name?: string; value?: string }>(),
  { look: 'plain', type: 'submit' });
</script>

<template>
  <button :type="props.type" :name="name" :value="value" :class="[BTN_BASE, BTN_LOOKS[props.look], FOCUS_LOOK]"><slot /></button>
</template>
