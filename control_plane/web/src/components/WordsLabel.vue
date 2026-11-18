<script setup lang="ts">
// A small caps name above the field it labels (stylesheet.py:138-139).
defineProps<{ text: string }>();
</script>

<template>
  <label class="block"><span class="mb-2 block text-[12px] font-bold uppercase tracking-[.04em] text-muted">{{ text }}</span><slot /></label>
</template>
