<script setup lang="ts">
// A bordered box: a head with a violet label and an action at its right, then the body text (stylesheet.py:91-94, 140).
import { BOX_LOOK } from './looks';
</script>

<template>
  <div :class="BOX_LOOK">
    <div class="flex items-center gap-2.5 border-b border-line py-2.5 pr-3 pl-4">
      <span class="text-[12px] font-bold uppercase tracking-[.04em] text-accent"><slot name="label" /></span>
      <span v-if="$slots.action" class="ml-auto"><slot name="action" /></span>
    </div>
    <div class="whitespace-pre-wrap px-4 py-[13px] text-strong wrap-anywhere"><slot /></div>
  </div>
</template>
