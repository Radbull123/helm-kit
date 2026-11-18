<script setup lang="ts">
// Every decision as a table, under the filters that live in the URL; the foot says when the list holds rows back.
import { computed } from 'vue';
import type { components } from '../api/types.gen';
import { decisionsView } from '../api/views';
import DataTable from '../components/DataTable.vue';
import type { FilterChip, FilterGroup } from '../components/filters';
import FilterBar from '../components/FilterBar.vue';
import Foot from '../components/Foot.vue';
import { BTN_BASE, BTN_LOOKS, CELL_LOOKS, HEADING_COUNT_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import SortHeader from '../components/SortHeader.vue';
import TextFilter from '../components/TextFilter.vue';
import TextLink from '../components/TextLink.vue';
import TokenText from '../components/TokenText.vue';
import Tools from '../components/Tools.vue';
import { useListQuery } from '../composables/useListQuery';
import { useView } from '../composables/useView';
import { DECISIONS_PATH, recordPath, WAITING_VERDICTS_PATH } from '../paths';
import { heldBackLine, nextSort } from './listControls';

type DecisionsView = components['schemas']['DecisionsView'];

const COLUMNS = [['Id', 'id'], ['Decision', 'title'], ['Status', 'status'], ['By', 'by'], ['Question', 'question'], ['Created', 'created']] as const;
const STATUSES = [['all', 'all'], ['waiting for approval', 'waiting'], ['active', 'active'], ['replaced', 'replaced']] as const;
const AUTHORS = ['owner', 'product', 'lead', 'default', 'inferred'] as const;
const QUIET_BUTTON_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;

const { query, linkTo, carried } = useListQuery('decisions');
const { view, meta } = useView(() => decisionsView(query.value));

function chipsOf(view: DecisionsView): readonly FilterGroup[] {
  const chip = (text: string, to: string, active: boolean, count?: number): FilterChip => ({ text, to, active, count });
  return [
    { name: 'Status', chips: STATUSES.map(([text, status]) => chip(text, linkTo({ status }), view.status === status, view.status_counts?.[status])) },
    { name: 'By', chips: [chip('anyone', linkTo({ by: '' }), view.by === ''),
      ...AUTHORS.map((author) => chip(author, linkTo({ by: author }), view.by === author, view.by_counts?.[author]))] },
  ];
}
const groups = computed(() => (view.value ? chipsOf(view.value) : []));
const heldBack = computed(() => (view.value ? heldBackLine(view.value.rows.length, view.value.matched) : null));
</script>

<template>
  <Page v-if="view">
    <h1>Decisions<span :class="HEADING_COUNT_LOOK">{{ view.matched }}</span></h1>
    <FilterBar :groups="groups">
      <template #Status><TextLink :to="WAITING_VERDICTS_PATH" :look="QUIET_BUTTON_LOOK">Give verdicts in Waiting for you</TextLink></template>
      <Tools name="Text">
        <TextFilter :action="DECISIONS_PATH" :hidden="carried(['q'])" :text="view.q" placeholder="Filter by words in the decision" />
      </Tools>
    </FilterBar>
    <DataTable>
      <template #head>
        <SortHeader v-for="[text, key] in COLUMNS" :key="key" :text="text" :to="linkTo(nextSort(view, key))"
                    :direction="key === view.sort ? (view.direction === 'desc' ? 'desc' : 'asc') : undefined" />
      </template>
      <tr v-for="row in view.rows" :key="row.id">
        <td :class="CELL_LOOKS.id"><TextLink :to="recordPath(row.id)" mono>{{ row.id }}</TextLink></td>
        <td :class="CELL_LOOKS.title">{{ row.title }}</td>
        <td><Pill :status="row.status" /></td>
        <td>{{ row.author }}</td>
        <td><TokenText :tokens="row.question" :pr-url-base="meta?.pr_url_base ?? null" /></td>
        <td :class="CELL_LOOKS.num">{{ row.created }}</td>
      </tr>
    </DataTable>
    <Foot v-if="heldBack">{{ heldBack }} · <TextLink :to="linkTo({ limit: 'all' })">show all</TextLink></Foot>
  </Page>
</template>
