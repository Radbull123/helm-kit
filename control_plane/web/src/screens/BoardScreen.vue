<script setup lang="ts">
// One module's tasks as columns by status, under the filters that live in the URL.
import { computed } from 'vue';
import { problemSentence } from '../api/problems';
import { boardView } from '../api/views';
import Card from '../components/Card.vue';
import FilterBar from '../components/FilterBar.vue';
import { COLUMN_COUNT_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import TokenText from '../components/TokenText.vue';
import { useListQuery } from '../composables/useListQuery';
import { useView } from '../composables/useView';
import { cardFoot, iterationContext } from './boardCards';
import { boardGroups, RETIRED_ITERATION } from './boardChips';

const props = defineProps<{ module: string }>();
const { query, linkTo } = useListQuery('board');
const { view, meta, error } = useView(() => boardView(props.module, query.value));
const groups = computed(() => (view.value ? boardGroups(view.value, linkTo) : []));
</script>

<template>
  <Page v-if="error"><Note>{{ problemSentence(error) }}</Note></Page>
  <Page v-if="view">
    <h1>{{ `${module} board` }}</h1>
    <FilterBar :groups="groups" />
    <div class="flex items-start gap-[18px] overflow-x-auto pb-2">
      <div v-for="column in view.columns" :key="column.status" class="flex flex-[0_0_310px] flex-col gap-2.5">
        <div class="flex items-center gap-2.5 px-0.5 pt-0.5 pb-1">
          <Pill :status="column.status" /><span :class="COLUMN_COUNT_LOOK">{{ column.cards.length }}</span>
        </div>
        <Card v-for="task in column.cards" :key="task.id" kind="Task" :record-id="task.id"
              :priority="typeof task.priority === 'string' ? task.priority : null" :context="iterationContext(task.iteration)" :foot="cardFoot(task)">
          <template #title><TokenText :tokens="task.title" :pr-url-base="meta?.pr_url_base ?? null" /></template>
          <template #chips>
            <Pill :status="column.status" /><Pill v-if="String(task.iteration) === RETIRED_ITERATION" status="retired" />
          </template>
        </Card>
      </div>
    </div>
  </Page>
</template>
