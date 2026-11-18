<script setup lang="ts">
// One row of tools under a small caps name (stylesheet.py:42-43).
defineProps<{ name: string }>();
</script>

<template>
  <div class="flex flex-wrap items-center gap-1.5">
    <span class="w-[62px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint">{{ name }}</span>
    <slot />
  </div>
</template>
