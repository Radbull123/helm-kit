<script setup lang="ts">
// Details for whoever wants them, folded away (stylesheet.py:101).
import { FOCUS_LOOK, SQUARE_FOCUS_LOOK } from './looks';
</script>

<template>
  <details class="mt-[18px] text-[12px] text-faint">
    <summary :class="['cursor-pointer', FOCUS_LOOK, SQUARE_FOCUS_LOOK]">Technical details</summary>
    <slot />
  </details>
</template>
