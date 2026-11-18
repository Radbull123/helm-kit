<script setup lang="ts">
// The records whose titles hold the words; an exact id is not a list but a record, which the server's page opens.
import { computed, watch } from 'vue';
import { useRoute } from 'vue-router';
import { problemSentence } from '../api/problems';
import { searchView } from '../api/views';
import DataTable from '../components/DataTable.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import SortHeader from '../components/SortHeader.vue';
import TextLink from '../components/TextLink.vue';
import { queryValue } from '../composables/useListQuery';
import { useView } from '../composables/useView';
import { recordPath } from '../paths';

const COLUMNS = ['Id', 'Kind', 'Status', 'Created', 'Title'] as const;

const route = useRoute();
const words = computed(() => String(queryValue(route.query.q, '')));
const { view, error } = useView(() => searchView(words.value));

// replace keeps the search out of the history; a full load, because the record page is the server's.
watch(view, (loaded) => {
  if (loaded?.go_to) window.location.replace(recordPath(loaded.go_to.id));
}, { immediate: true });
</script>

<template>
  <Page v-if="error"><Note>{{ problemSentence(error) }}</Note></Page>
  <Page v-if="view && !view.go_to">
    <h1>Search: {{ words }}<span :class="HEADING_COUNT_LOOK">{{ view.hits.length }}</span></h1>
    <DataTable>
      <template #head>
        <SortHeader v-for="text in COLUMNS" :key="text" :text="text" />
      </template>
      <tr v-for="hit in view.hits" :key="hit.id">
        <td :class="CELL_LOOKS.id"><TextLink :to="recordPath(hit.id)" mono>{{ hit.id }}</TextLink></td>
        <td>{{ hit.kind_label }}</td>
        <td><Pill :status="hit.status" /></td>
        <td :class="CELL_LOOKS.num">{{ hit.created }}</td>
        <td :class="CELL_LOOKS.title">{{ hit.title }}</td>
      </tr>
    </DataTable>
  </Page>
</template>
