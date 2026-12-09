<script setup lang="ts">
// The questions list: its rows and chip counts come from the API, filtered there; its columns, chips and labels are drawn here.
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { collectionResource, memoryResource } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import ListCell from '../components/ListCell.vue';
import { HEADING_COUNT_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import SortHeader from '../components/SortHeader.vue';
import TextFilter from '../components/TextFilter.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useCountedList } from '../composables/useCountedList';
import { useResource } from '../composables/useResource';
import { offeredModule } from '../lists/facets';
import { addressOf, hrefOf, readChosen } from '../lists/listAddress';
import { QUESTION_COLUMNS } from '../lists/listColumns';
import { directionOf, nextSort } from '../lists/sortChoice';
import { QUESTIONS_PATH } from '../paths';
import { chipsOf, QUESTION_FACETS, QUESTIONS_ADDRESS, requestsOf, type QuestionsChosen } from '../questions/questionsView';

const TEXT_ROW = 'Text';
const TEXT_PLACEHOLDER = 'Filter by words in the question';
const route = useRoute();
const router = useRouter();
const chosen = computed(() => readChosen(route.query, QUESTIONS_ADDRESS));
const { value: memory } = useResource(memoryResource);
// The module chips' own read, the same key as the module facet below, so it is asked once; it leaves the module out.
const { value: moduleFacet } = useResource(() => collectionResource('questions', requestsOf(chosen.value).facets.module));
// A module the screen does not offer is never sent: it is held back until the reads say, then dropped from the address.
const sentModule = computed(() => offeredModule(chosen.value.module, memory.value?.modules, moduleFacet.value?.items));
const asked = computed<QuestionsChosen>(() => ({ ...chosen.value, module: sentModule.value ?? '' }));
const { rows, facets, problem } = useCountedList((query) => collectionResource('questions', query), QUESTION_FACETS, () => requestsOf(asked.value));
const shown = computed(() => rows.value ?? []);
const toolbar = computed(() => chipsOf(asked.value, facets.value, memory.value?.modules ?? []));
const hrefWith = (changed: Partial<QuestionsChosen>): string => hrefOf(QUESTIONS_PATH, addressOf({ ...chosen.value, ...changed }, QUESTIONS_ADDRESS));

// replace, not push: the address loses a module the screen never offered, as the old page fell back, with no history entry.
watch(sentModule, (checked) => {
  if (checked === '' && chosen.value.module !== '') void router.replace(hrefWith({ module: '' }));
}, { immediate: true });

function filterBy(text: string): void {
  void router.push(hrefWith({ q: text }));
}
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <h1>Questions<span :class="HEADING_COUNT_LOOK">{{ shown.length }}</span></h1>
    <Toolbar>
      <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
        <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
      </ToolRow>
      <ToolRow :label="TEXT_ROW"><TextFilter :text="chosen.q" :placeholder="TEXT_PLACEHOLDER" @filter="filterBy" /></ToolRow>
    </Toolbar>
    <DataTable>
      <template #head>
        <SortHeader v-for="column in QUESTION_COLUMNS" :key="column.heading" :text="column.heading"
          :to="column.sort === null ? undefined : hrefWith({ sort: nextSort(chosen.sort, column.sort) })" :direction="directionOf(chosen.sort, column.sort)" />
      </template>
      <tr v-for="row in shown" :key="row.id"><ListCell v-for="column in QUESTION_COLUMNS" :key="column.heading" :cell="column.cell" :row="row" /></tr>
    </DataTable>
  </Page>
</template>
