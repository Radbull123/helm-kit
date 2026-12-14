<script setup lang="ts">
// A module's board: its tasks in four columns by status, five with Show retired, filtered and sorted on the server, laid out and counted here.
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { collectionResource, memoryResource } from '../api/resources';
import { BOARD_ADDRESS, BOARD_FACETS, boardParams, boardToolbar, columnsOf } from '../board/boardView';
import { taskCard } from '../cards/cardOf';
import Card from '../components/Card.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useCountedList } from '../composables/useCountedList';
import { useResource } from '../composables/useResource';
import { readChosen } from '../lists/listAddress';
import NotFoundScreen from './NotFoundScreen.vue';

const props = defineProps<{ module: string }>();
const route = useRoute();
const chosen = computed(() => readChosen(route.query, BOARD_ADDRESS));
const { value: memory } = useResource(memoryResource);
const { rows, facets, problem } = useCountedList((query) => collectionResource('tasks', query), BOARD_FACETS, () => boardParams(props.module, chosen.value));
// A module memory does not list has no board, as the old page's 404 said; decided once memory has answered.
const notFound = computed(() => memory.value !== undefined && !memory.value.modules.includes(props.module));
const columns = computed(() => columnsOf(rows.value ?? [], chosen.value.retired));
const toolbar = computed(() => boardToolbar(props.module, chosen.value, facets.value.iteration, facets.value.label));
</script>

<template>
  <NotFoundScreen v-if="notFound" />
  <template v-else>
    <ScreenProblem :problem="problem" />
    <Page>
      <h1>{{ module }} board</h1>
      <Toolbar>
        <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
          <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
        </ToolRow>
      </Toolbar>
      <div class="flex items-start gap-[18px] overflow-x-auto pb-2">
        <section v-for="column in columns" :key="column.status" :aria-label="column.status" class="flex flex-[0_0_310px] flex-col gap-2.5">
          <header class="flex items-center gap-2.5 px-0.5 pt-0.5 pb-1"><Pill :status="column.status" /><span class="text-[14px] text-muted">{{ column.tasks.length }}</span></header>
          <Card v-for="task in column.tasks" :key="task.id" :card="taskCard(task)" />
        </section>
      </div>
    </Page>
  </template>
</template>
