<script setup lang="ts" generic="Row extends { readonly name: string }">
// A record's facts: a name, then a value the caller draws (stylesheet.py:85).
defineProps<{ rows: readonly Row[] }>();
defineSlots<{ value(props: { row: Row }): unknown }>();
</script>

<template>
  <dl class="m-0 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-[9px] text-[13.5px]">
    <template v-for="row in rows" :key="row.name">
      <dt class="text-muted">{{ row.name }}</dt>
      <dd class="m-0 text-ink wrap-anywhere"><slot name="value" :row="row" /></dd>
    </template>
  </dl>
</template>
