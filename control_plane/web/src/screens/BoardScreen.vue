<script setup lang="ts">
// A module's board: its tasks in four columns by status, five with Show retired, filtered and sorted on the server, laid out and counted here;
// with owner access, its cards carry the status control and move by drag between visible columns.
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { isFeatureStatus, type FeatureStatus } from '../api/owner';
import { collectionResource, memoryResource, type RecordReply } from '../api/resources';
import { BOARD_FACETS, boardParams, boardToolbar, columnsOf, readBoardChosen } from '../board/boardView';
import { mayMove, placedTasks } from '../board/boardMoves';
import { taskCard } from '../cards/cardOf';
import Card from '../components/Card.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useCountedList } from '../composables/useCountedList';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useResource } from '../composables/useResource';
import { useStatusMoves } from '../composables/useStatusMoves';
import StatusControl from '../owner/StatusControl.vue';
import NotFoundScreen from './NotFoundScreen.vue';

const props = defineProps<{ module: string }>();
const route = useRoute();
const chosen = computed(() => readBoardChosen(route.query));
const { value: memory } = useResource(memoryResource);
const { rows, facets, problem } = useCountedList((query) => collectionResource('tasks', query), BOARD_FACETS, () => boardParams(props.module, chosen.value));
// A module memory does not list has no board, as the old page's 404 said; decided once memory has answered.
const notFound = computed(() => memory.value !== undefined && !memory.value.modules.includes(props.module));
const { canWrite } = useOwnerSession();
const { running, line, move } = useStatusMoves();
const columns = computed(() => columnsOf(placedTasks(rows.value ?? [], running.value), chosen.value.retired));
const toolbar = computed(() => boardToolbar(props.module, chosen.value, facets.value.iteration, facets.value.label));
const dragged = ref<RecordReply>();
const DRAG_TYPE = 'text/plain';  // Firefox starts a drag only when some data is set
const DROP_TARGET_LOOK = 'rounded-xl outline-2 outline-dashed outline-accent';
const MOVING_LOOK = 'opacity-50';

function startMove(task: RecordReply, to: FeatureStatus): void {
  if (!mayMove(task.id, running.value) || !isFeatureStatus(task.status) || task.status === to) return;
  move({ module: props.module, feature_id: task.id, from_status: task.status, to });
}

function startDrag(event: DragEvent, task: RecordReply): void {
  if (!canWrite.value) return;  // a link dragged on a locked board is a plain link drag, so it is left alone
  if (!mayMove(task.id, running.value)) {
    event.preventDefault();  // a card whose move runs cannot start another, even from text dragged inside it
    return;
  }
  event.dataTransfer?.setData(DRAG_TYPE, task.id);
  dragged.value = task;
}

function takesDrop(status: string): boolean {
  return dragged.value !== undefined && dragged.value.status !== status;
}

function dropOn(status: FeatureStatus): void {
  const task = dragged.value;
  dragged.value = undefined;
  if (task !== undefined) startMove(task, status);
}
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
      <p v-if="line?.alert" role="alert" class="m-0 mb-2 text-ink">{{ line.text }}</p>
      <p class="sr-only" aria-live="polite">{{ line && !line.alert ? line.text : '' }}</p>
      <div class="flex items-start gap-[18px] overflow-x-auto pb-2">
        <section v-for="column in columns" :key="column.status" :aria-label="column.status" class="flex flex-[0_0_310px] flex-col gap-2.5"
          :class="takesDrop(column.status) ? DROP_TARGET_LOOK : ''"
          @dragover="takesDrop(column.status) && $event.preventDefault()" @drop.prevent="dropOn(column.status)">
          <header class="flex items-center gap-2.5 px-0.5 pt-0.5 pb-1"><Pill :status="column.status" /><span class="text-[14px] text-muted">{{ column.tasks.length }}</span></header>
          <Card v-for="task in column.tasks" :key="task.id" :card="taskCard(task)" :draggable="canWrite && mayMove(task.id, running)"
            :class="dragged?.id === task.id || !mayMove(task.id, running) ? MOVING_LOOK : ''" @dragstart="startDrag($event, task)"
            @dragend="dragged = undefined">
            <template v-if="canWrite && isFeatureStatus(task.status)" #status>
              <StatusControl :record-id="task.id" :status="task.status ?? ''" :disabled="!mayMove(task.id, running)" @choose="(to) => startMove(task, to)" />
            </template>
          </Card>
        </section>
      </div>
    </Page>
  </template>
</template>
