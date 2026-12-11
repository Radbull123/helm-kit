<script setup lang="ts">
// Search: a text that is a record's id, as typed or in capitals, opens that record; any other text lists the records whose
// titles hold its words, of every kind, in memory's order.
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { firstProblem } from '../api/problems';
import { recordsResource } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import ListCell from '../components/ListCell.vue';
import { HEADING_COUNT_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import SortHeader from '../components/SortHeader.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useResource } from '../composables/useResource';
import { readChosen } from '../lists/listAddress';
import { SEARCH_COLUMNS } from '../lists/listColumns';
import { recordPath } from '../paths';
import { jumpTarget, SEARCH_ADDRESS, searchChips, searchReads, spellingsOf } from '../search/searchView';

const route = useRoute();
const router = useRouter();
const chosen = computed(() => readChosen(route.query, SEARCH_ADDRESS));
const text = computed(() => chosen.value.q);
const spellings = computed(() => spellingsOf(text.value));
const reads = computed(() => searchReads(text.value, chosen.value.retired));
const asked = computed(() => text.value !== '');
const { value: found, problem: foundProblem } = useResource(() => recordsResource(reads.value.found), asked);
const { value: hits, problem: hitsProblem } = useResource(() => recordsResource(reads.value.hits), asked);
const target = computed(() => (asked.value && found.value ? jumpTarget(found.value.items, spellings.value) : null));
const shown = computed(() => (asked.value ? hits.value?.items ?? [] : []));
const problem = computed(() => firstProblem([foundProblem.value, hitsProblem.value]));
const toolbar = computed(() => searchChips(chosen.value));

// replace, not push: a search that opens a record leaves no history entry, as the old redirect left none.
watch(target, (record) => {
  if (record !== null) void router.replace(recordPath(record));
}, { immediate: true });
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page v-if="target === null">
    <h1>Search: {{ text }}<span :class="HEADING_COUNT_LOOK">{{ shown.length }}</span></h1>
    <Toolbar>
      <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
        <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
      </ToolRow>
    </Toolbar>
    <DataTable>
      <template #head><SortHeader v-for="column in SEARCH_COLUMNS" :key="column.heading" :text="column.heading" /></template>
      <tr v-for="row in shown" :key="row.id"><ListCell v-for="column in SEARCH_COLUMNS" :key="column.heading" :cell="column.cell" :row="row" /></tr>
    </DataTable>
  </Page>
</template>
