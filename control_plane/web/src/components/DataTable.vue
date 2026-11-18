<script setup lang="ts">
// One table for every list: a head row of SortHeaders, then the rows; the cell rules sit on the table (`.tbl`, `table`, `th`, `td`).
const TABLE_LOOK = 'w-full border-collapse text-[14px] '
  + '[&_td]:border-b [&_td]:border-line [&_td]:px-3 [&_td]:py-2 [&_td]:text-left [&_td]:align-top '
  + '[&_tr:last-child_td]:border-b-0 [&_tbody_tr:hover_td]:bg-hover';
</script>

<template>
  <div class="overflow-x-auto rounded-xl border border-line bg-card">
    <table :class="TABLE_LOOK">
      <thead><tr><slot name="head" /></tr></thead>
      <tbody><slot /></tbody>
    </table>
  </div>
</template>
