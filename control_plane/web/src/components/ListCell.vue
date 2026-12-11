<script setup lang="ts">
// One cell of a list row, drawn by its column's kind; a new kind of column is one case here.
import type { RecordReply } from '../api/resources';
import type { ListCellKind } from '../lists/listColumns';
import { authorGroup, isBlocking, isRetired, RETIRED_STATE } from '../lists/recordGroups';
import { kindLabel, priorityOf, textOf } from '../record/recordFacts';
import { createdDay, labelWordsOf, retiredLine, stateOf } from '../record/recordLabels';
import { NO_PR_LINKS } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import { listedTitle } from '../record/recordTitle';
import Label from './Label.vue';
import { CELL_LOOKS, MARK_LINE_LOOK, ROW_LOOK } from './looks';
import Pill from './Pill.vue';
import Pri from './Pri.vue';
import RecordLink from './RecordLink.vue';

defineProps<{ cell: ListCellKind; row: RecordReply }>();
</script>

<template>
  <td v-if="cell === 'priority'"><Pri :priority="priorityOf(row)" /></td>
  <td v-else-if="cell === 'id'" :class="CELL_LOOKS.id"><RecordLink :target="row" mono>{{ row.id }}</RecordLink></td>
  <td v-else-if="cell === 'title'" :class="CELL_LOOKS.title">{{ listedTitle(row) }}<div v-if="isRetired(row)" :class="MARK_LINE_LOOK">{{ retiredLine(row.fields) }}</div></td>
  <td v-else-if="cell === 'state'"><Pill :status="stateOf(row)" /><Pill v-if="isRetired(row)" :status="RETIRED_STATE" class="ml-1.5" /></td>
  <td v-else-if="cell === 'blocks'"><Label v-if="isBlocking(row)" text="blocks" hue="red" /></td>
  <td v-else-if="cell === 'labels'"><span :class="ROW_LOOK"><Label v-for="(label, position) in labelWordsOf(row)" :key="position" :text="label" /></span></td>
  <td v-else-if="cell === 'module'">{{ row.module }}</td>
  <td v-else-if="cell === 'task'"><RecordText :text="textOf(row.fields.feature)" :named="row" :linking="NO_PR_LINKS" /></td>
  <td v-else-if="cell === 'question'"><RecordText :text="textOf(row.fields.question)" :named="row" :linking="NO_PR_LINKS" /></td>
  <td v-else-if="cell === 'by'">{{ authorGroup(row) }}</td>
  <td v-else-if="cell === 'kind'">{{ kindLabel(row.kind) }}</td>
  <td v-else :class="CELL_LOOKS.num">{{ createdDay(row.created_at) }}</td>
</template>
