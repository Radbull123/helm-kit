<script setup lang="ts">
// A task's checklist as the server works it out by harness complete's rule: each item's state and deciding evidence, its other runs folded shut.
import type { RecordReply } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import { HEADING_COUNT_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import Pill from '../components/Pill.vue';
import RecordLink from '../components/RecordLink.vue';
import SortHeader from '../components/SortHeader.vue';
import type { PrLinking } from './recordParts';
import RecordText from './RecordText.vue';

defineProps<{ reply: RecordReply; linking: PrLinking }>();
const COLUMNS = ['State', 'Item', 'Decided by'] as const;
const HEADING = 'Checklist';
const OLDER = 'older';
const NO_EVIDENCE = '—';
const REVISION_LOOK = `${MONO_LOOK} wrap-anywhere`;
const SUMMARY_LOOK = 'cursor-pointer text-[13px] text-muted';
</script>

<template>
  <template v-if="reply.checklist?.length">
    <h2>{{ HEADING }}<span :class="HEADING_COUNT_LOOK">{{ reply.checklist.length }}</span></h2>
    <DataTable>
      <template #head><SortHeader v-for="column in COLUMNS" :key="column" :text="column" /></template>
      <tr v-for="item in reply.checklist" :key="item.id">
        <td><Pill :status="item.state" /></td>
        <td>
          <RecordText :text="item.text" :named="reply" :linking="linking" />
          <details v-if="item.older.length">
            <summary :class="SUMMARY_LOOK">{{ item.older.length }} {{ OLDER }}</summary>
            <ul>
              <li v-for="run in item.older" :key="run.id" :class="ROW_LOOK">
                <RecordLink :target="run" mono>{{ run.id }}</RecordLink> <span :class="REVISION_LOOK">{{ run.artifact_rev }}</span> <Pill :status="run.result ?? ''" />
              </li>
            </ul>
          </details>
        </td>
        <td>
          <span v-if="item.deciding" :class="ROW_LOOK"><RecordLink :target="item.deciding" mono>{{ item.deciding.id }}</RecordLink> <span :class="REVISION_LOOK">{{ item.deciding.artifact_rev }}</span></span>
          <template v-else>{{ NO_EVIDENCE }}</template>
        </td>
      </tr>
    </DataTable>
  </template>
</template>
