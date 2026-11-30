<script setup lang="ts">
// A table heading; the later list screens make it a link that sorts its column.
defineProps<{ text: string }>();
</script>

<template>
  <th class="whitespace-nowrap border-b border-line px-3 py-2 text-left align-top text-[11px] font-semibold uppercase tracking-[.06em] text-faint">{{ text }}</th>
</template>
