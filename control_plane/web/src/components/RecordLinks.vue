<script setup lang="ts">
// Record ids as links, set apart by commas: the list a confirmation, a result and a preview row each draw.
import { recordPath, type RecordRef } from '../paths';
import TextLink from './TextLink.vue';

defineProps<{ records: readonly RecordRef[] }>();
</script>

<template>
  <span>
    <template v-for="(record, position) in records" :key="record.id">
      <template v-if="position > 0">, </template>
      <TextLink :to="recordPath(record)" mono>{{ record.id }}</TextLink>
    </template>
  </span>
</template>
