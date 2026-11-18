<script setup lang="ts">
// Every question as a table, under the filters that live in the URL; the headers sort it, the words filter is a GET form.
import { computed } from 'vue';
import type { components } from '../api/types.gen';
import { questionsView } from '../api/views';
import DataTable from '../components/DataTable.vue';
import type { FilterChip, FilterGroup } from '../components/filters';
import FilterBar from '../components/FilterBar.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK } from '../components/looks';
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
import { nextSort } from './listControls';

type QuestionsView = components['schemas']['QuestionsView'];

const COLUMNS = [['Pri', 'priority'], ['Id', 'id'], ['Question', 'title'], ['Status', 'status'], ['Blocks', 'blocking'], ['Module', 'module'],
  ['Task', 'task'], ['Created', 'created']] as const;
const STATES = ['open', 'all'] as const;
const PRIORITIES = ['P0', 'P1', 'P2', 'P3', 'none'] as const;
const NO_PRIORITY = 'none';
const BLOCKS_WORK = '1';

const { query, linkTo, carried } = useListQuery('questions');
const { view, meta } = useView(() => questionsView(query.value));

function chipsOf(view: QuestionsView): readonly FilterGroup[] {
  const modules = Object.entries(view.module_counts ?? {});
  const priorities = PRIORITIES.filter((name) => name !== NO_PRIORITY || view.priority_counts?.[name] || view.priority === name);
  const chip = (text: string, to: string, active: boolean, count?: number): FilterChip => ({ text, to, active, count });
  return [
    { name: 'Show', chips: STATES.map((state) => chip(state, linkTo({ state }), view.state === state, view.state_counts?.[state])) },
    { name: 'Module', chips: [chip('all', linkTo({ module: '' }), view.module === ''),
      ...modules.map(([name, count]) => chip(name, linkTo({ module: name }), view.module === name, count))] },
    { name: 'Priority', chips: [chip('all', linkTo({ priority: '' }), view.priority === ''),
      ...priorities.map((name) => chip(name, linkTo({ priority: name }), view.priority === name, view.priority_counts?.[name]))] },
    { name: 'Blocks', chips: [chip('any', linkTo({ blocking: '' }), !view.blocking),
      chip('blocks work', linkTo({ blocking: BLOCKS_WORK }), view.blocking, view.blocking_counts?.yes)] },
  ];
}
const groups = computed(() => (view.value ? chipsOf(view.value) : []));
</script>

<template>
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
                    :direction="key === view.sort ? (view.direction === 'desc' ? 'desc' : 'asc') : undefined" />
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
