<script setup lang="ts">
// One cell of a list row, drawn by its column's kind; a new kind of column is one case here.
import type { RecordReply } from '../api/resources';
import type { ListCellKind } from '../lists/listColumns';
import { authorGroup, isBlocking } from '../lists/recordGroups';
import { recordPath } from '../paths';
import { kindLabel, priorityOf, textOf } from '../record/recordFacts';
import { createdDay, stateOf } from '../record/recordLabels';
import { NO_PR_LINKS } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import { listedTitle } from '../record/recordTitle';
import Label from './Label.vue';
import { CELL_LOOKS } from './looks';
import Pill from './Pill.vue';
import Pri from './Pri.vue';
import TextLink from './TextLink.vue';

defineProps<{ cell: ListCellKind; row: RecordReply }>();
</script>

<template>
  <td v-if="cell === 'priority'"><Pri :priority="priorityOf(row)" /></td>
  <td v-else-if="cell === 'id'" :class="CELL_LOOKS.id"><TextLink :to="recordPath(row)" mono>{{ row.id }}</TextLink></td>
  <td v-else-if="cell === 'title'" :class="CELL_LOOKS.title">{{ listedTitle(row) }}</td>
  <td v-else-if="cell === 'state'"><Pill :status="stateOf(row)" /></td>
  <td v-else-if="cell === 'blocks'"><Label v-if="isBlocking(row)" text="blocks" hue="red" /></td>
  <td v-else-if="cell === 'module'">{{ row.module }}</td>
  <td v-else-if="cell === 'task'"><RecordText :text="textOf(row.fields.feature)" :mentions="row.mentions" :linking="NO_PR_LINKS" /></td>
  <td v-else-if="cell === 'question'"><RecordText :text="textOf(row.fields.question)" :mentions="row.mentions" :linking="NO_PR_LINKS" /></td>
  <td v-else-if="cell === 'by'">{{ authorGroup(row) }}</td>
  <td v-else-if="cell === 'kind'">{{ kindLabel(row.kind) }}</td>
  <td v-else :class="CELL_LOOKS.num">{{ createdDay(row.created_at) }}</td>
</template>
