<script setup lang="ts">
// A record's state as the server decides it: the status pill and, for a request another action settled, a link to that action.
import type { RecordSummary } from '../api/resources';
import { ROW_LOOK } from '../components/looks';
import Pill from '../components/Pill.vue';
import RecordLink from '../components/RecordLink.vue';
import { SETTLED_BY, stateOf } from './recordLabels';

defineProps<{ summary: RecordSummary }>();
</script>

<template>
  <span :class="ROW_LOOK">
    <Pill :status="stateOf(summary)" />
    <span v-if="summary.settled_by">{{ SETTLED_BY }} <RecordLink :target="summary.settled_by" mono>{{ summary.settled_by.id }}</RecordLink></span>
  </span>
</template>
