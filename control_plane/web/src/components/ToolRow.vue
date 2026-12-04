<script setup lang="ts">
// One row of a toolbar: its label, then its chips and any control (`.tools`, `.lbl`); named by its label for assistive tools.
defineProps<{ label: string }>();
</script>

<template>
  <div role="group" :aria-label="label" class="flex flex-wrap items-center gap-1.5">
    <span class="w-[62px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint">{{ label }}</span>
    <slot />
  </div>
</template>
