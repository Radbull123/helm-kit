<script setup lang="ts">
// A task's status where the owner reads it, as one part a page or a side panel can hold: the control when the owner can write here,
// else the plain pill, and each move's outcome said in a live region.
import { computed } from 'vue';
import { isFeatureStatus, type FeatureStatus } from '../api/owner';
import type { RecordSummary } from '../api/resources';
import { mayMove, placedTasks } from '../board/boardMoves';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useStatusMoves } from '../composables/useStatusMoves';
import RecordState from '../record/RecordState.vue';
import StatusControl from './StatusControl.vue';

const props = defineProps<{ task: RecordSummary }>();
const { canWrite } = useOwnerSession();
const { running, line, move } = useStatusMoves();
const shown = computed(() => placedTasks([props.task], running.value)[0] ?? props.task);
// A move's outcome belongs to the task it was for: another task on this part shows none of it.
const shownLine = computed(() => (line.value?.featureId === props.task.id ? line.value : undefined));

function choose(to: FeatureStatus): void {
  const from = props.task.status;
  if (isFeatureStatus(from) && mayMove(props.task.id, running.value)) move({ module: props.task.module, feature_id: props.task.id, from_status: from, to });
}
</script>

<template>
  <span class="inline-flex flex-col gap-1">
    <StatusControl v-if="canWrite && isFeatureStatus(task.status)" :record-id="task.id" :status="shown.status ?? ''"
      :disabled="!mayMove(task.id, running)" @choose="choose" />
    <RecordState v-else :summary="task" />
    <span class="sr-only" aria-live="polite">{{ shownLine && !shownLine.alert ? shownLine.text : '' }}</span>
    <span v-if="shownLine?.alert" role="alert" class="text-ink">{{ shownLine.text }}</span>
  </span>
</template>
