<script setup lang="ts">
// Every question as a table, under the filters that live in the URL; the headers sort it, the words filter is a GET form.
import { computed } from 'vue';
import { problemSentence } from '../api/problems';
import { questionsView } from '../api/views';
import DataTable from '../components/DataTable.vue';
import FilterBar from '../components/FilterBar.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import SortHeader from '../components/SortHeader.vue';
import TextFilter from '../components/TextFilter.vue';
import TextLink from '../components/TextLink.vue';
import TokenText from '../components/TokenText.vue';
import Tools from '../components/Tools.vue';
import { useListQuery } from '../composables/useListQuery';
import { useView } from '../composables/useView';
import { QUESTIONS_PATH, recordPath } from '../paths';
import { questionsGroups } from './listChips';
import { nextSort, sortedDirection } from './listControls';

const COLUMNS = [['Pri', 'priority'], ['Id', 'id'], ['Question', 'title'], ['Status', 'status'], ['Blocks', 'blocking'], ['Module', 'module'],
  ['Task', 'task'], ['Created', 'created']] as const;

const { query, linkTo, carried } = useListQuery('questions');
const { view, meta, error } = useView(() => questionsView(query.value));

const groups = computed(() => (view.value ? questionsGroups(view.value, linkTo) : []));
</script>

<template>
  <Page v-if="error"><Note>{{ problemSentence(error) }}</Note></Page>
  <Page v-if="view">
    <h1>Questions<span :class="HEADING_COUNT_LOOK">{{ view.rows.length }}</span></h1>
    <FilterBar :groups="groups">
      <Tools name="Text">
        <TextFilter :action="QUESTIONS_PATH" :hidden="carried(['q'])" :text="view.q" placeholder="Filter by words in the question" />
      </Tools>
    </FilterBar>
    <DataTable>
      <template #head>
        <SortHeader v-for="[text, key] in COLUMNS" :key="key" :text="text" :to="linkTo(nextSort(view, key))"
                    :direction="sortedDirection(view, key)" />
      </template>
      <tr v-for="row in view.rows" :key="row.id">
        <td><Pri :priority="row.priority == null ? null : String(row.priority)" /></td>
        <td :class="CELL_LOOKS.id"><TextLink :to="recordPath(row.id)" mono>{{ row.id }}</TextLink></td>
        <td :class="CELL_LOOKS.title">{{ row.title }}</td>
        <td><Pill :status="row.status" /></td>
        <td><Label v-if="row.blocking" text="blocks" hue="red" /></td>
        <td>{{ row.module }}</td>
        <td><TokenText :tokens="row.task" :pr-url-base="meta?.pr_url_base ?? null" /></td>
        <td :class="CELL_LOOKS.num">{{ row.created }}</td>
      </tr>
    </DataTable>
  </Page>
</template>
