<script setup lang="ts">
// The decisions list: its rows and chip counts come from the API, filtered there; the first 200 are shown unless all are asked for.
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { collectionResource } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import Foot from '../components/Foot.vue';
import ListCell from '../components/ListCell.vue';
import { BTN_BASE, BTN_LOOKS, HEADING_COUNT_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import SortHeader from '../components/SortHeader.vue';
import TextFilter from '../components/TextFilter.vue';
import TextLink from '../components/TextLink.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useCountedList } from '../composables/useCountedList';
import { chipsOf, DECISION_FACETS, DECISION_STATUS_ROW, DECISIONS_ADDRESS, isCut, requestsOf, shownRows, type DecisionsChosen } from '../decisions/decisionsView';
import { addressOf, hrefOf, readChosen, withLabel } from '../lists/listAddress';
import { DECISION_COLUMNS } from '../lists/listColumns';
import { directionOf, nextSort } from '../lists/sortChoice';
import { DECISIONS_PATH, WAITING_DECISIONS_PATH } from '../paths';

const TEXT_ROW = 'Text';
const TEXT_PLACEHOLDER = 'Filter by words in the decision';
const VERDICTS_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
const route = useRoute();
const router = useRouter();
const chosen = computed(() => readChosen(route.query, DECISIONS_ADDRESS));
const { rows, facets, problem } = useCountedList((query) => collectionResource('decisions', query), DECISION_FACETS, () => requestsOf(chosen.value));
const matched = computed(() => rows.value ?? []);
const shown = computed(() => shownRows(matched.value, chosen.value.limit));
const toolbar = computed(() => chipsOf(chosen.value, facets.value));
const hrefWith = (changed: Partial<DecisionsChosen>): string => hrefOf(DECISIONS_PATH, addressOf({ ...chosen.value, ...changed }, DECISIONS_ADDRESS));

function filterBy(text: string): void {
  void router.push(hrefWith({ q: text }));
}
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <h1>Decisions<span :class="HEADING_COUNT_LOOK">{{ matched.length }}</span></h1>
    <Toolbar>
      <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
        <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
        <TextLink v-if="row.label === DECISION_STATUS_ROW" :to="withLabel(WAITING_DECISIONS_PATH, chosen.label)" :look="VERDICTS_LOOK">Give verdicts in Waiting for you</TextLink>
      </ToolRow>
      <ToolRow :label="TEXT_ROW"><TextFilter :text="chosen.q" :placeholder="TEXT_PLACEHOLDER" @filter="filterBy" /></ToolRow>
    </Toolbar>
    <DataTable>
      <template #head>
        <SortHeader v-for="column in DECISION_COLUMNS" :key="column.heading" :text="column.heading"
          :to="column.sort === null ? undefined : hrefWith({ sort: nextSort(chosen.sort, column.sort) })" :direction="directionOf(chosen.sort, column.sort)" />
      </template>
      <tr v-for="row in shown" :key="row.id"><ListCell v-for="column in DECISION_COLUMNS" :key="column.heading" :cell="column.cell" :row="row" /></tr>
    </DataTable>
    <Foot v-if="isCut(shown.length, matched.length)">Showing {{ shown.length }} of {{ matched.length }} · <TextLink :to="hrefWith({ limit: true })">show all</TextLink></Foot>
  </Page>
</template>
