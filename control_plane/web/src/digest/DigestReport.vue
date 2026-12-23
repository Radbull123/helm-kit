<script setup lang="ts">
// The report under a digest day's head, drawn from its view as text: decisions, moved tasks, next steps, the write check and Details.
import { computed } from 'vue';
import type { DigestDayView } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import { CELL_LOOKS, FOCUS_LOOK, HEADING_COUNT_LOOK, MONO_LOOK } from '../components/looks';
import RecordLink from '../components/RecordLink.vue';
import SortHeader from '../components/SortHeader.vue';
import { doneRow, flaggedTarget, foldedRows, movedHeading, movedRow, nextStep, writesLine } from './digestView';
import TaskLane from './TaskLane.vue';

const props = defineProps<{ view: DigestDayView }>();
const leads = computed(() => props.view.next.map((step) => ({ name: step.lead, step })));
const flagged = computed(() => props.view.write_check.flagged.map((id) => ({ id, target: flaggedTarget(id) })));
const ID_CELL_LOOK = [CELL_LOOKS.id, MONO_LOOK];
</script>

<template>
  <h2>What you decided<span :class="HEADING_COUNT_LOOK">{{ view.decisions.length }}</span></h2>
  <p v-if="view.decisions.length === 0" class="text-muted">none</p>
  <ul v-else>
    <li v-for="decision in view.decisions" :key="decision.id" class="border-b border-line py-2 wrap-anywhere last:border-b-0">
      {{ decision.line }} <RecordLink :target="{ kind: 'decision', id: decision.id }" mono>{{ decision.id }}</RecordLink>
    </li>
  </ul>

  <h2>{{ movedHeading(view.day, view.since) }}</h2>
  <div class="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-x-8">
    <TaskLane name="Done today" :rows="view.moves.done.map(doneRow)" />
    <TaskLane name="Started today" :rows="view.moves.started.map(movedRow)" />
    <TaskLane name="New and retired" :rows="foldedRows(view.moves.new_and_retired)" />
  </div>

  <h2>Next</h2>
  <p v-if="leads.length === 0" class="text-muted">none</p>
  <Facts v-else :rows="leads" class="max-wide:grid-cols-1 max-wide:gap-y-0.5 max-wide:[&>dt~dt]:mt-2"><template #value="{ row }">{{ nextStep(row.step) }}</template></Facts>

  <h2>Write check</h2>
  <p class="max-w-[76ch] wrap-anywhere">
    {{ writesLine(view.write_check.channels) }}
    <template v-if="flagged.length === 0">Nothing is flagged.</template>
    <template v-else>Flagged: <template v-for="({ id, target }, position) in flagged" :key="position"
      >{{ position === 0 ? '' : ', ' }}<RecordLink v-if="target" :target="target" mono class="whitespace-nowrap">{{ id }}</RecordLink><template v-else>{{ id }}</template></template>.</template>
  </p>

  <details class="mt-7">
    <summary :class="['mb-2.5 cursor-pointer text-muted', FOCUS_LOOK]"><h2 class="inline">Details</h2></summary>
    <p v-if="view.details.length === 0" class="text-muted">none</p>
    <DataTable v-else>
      <template #head><SortHeader v-for="column in ['Record', 'Kind', 'Channel', 'Your words', 'Commit']" :key="column" :text="column" /></template>
      <tr v-for="(row, position) in view.details" :key="position">
        <td :class="ID_CELL_LOOK">{{ row.id }}</td>
        <td>{{ row.kind }}</td>
        <td>{{ row.channel }}</td>
        <td class="min-w-60">{{ row.words }}</td>
        <td :class="ID_CELL_LOOK">{{ row.commit }}</td>
      </tr>
    </DataTable>
  </details>
</template>
