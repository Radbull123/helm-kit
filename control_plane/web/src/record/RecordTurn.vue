<script setup lang="ts">
// Whose turn the record is, apart from its status, as harness works it out; which other record it follows from; and why, when it is not certain.
import { computed } from 'vue';
import type { RecordReply, Turn } from '../api/resources';
import Pill from '../components/Pill.vue';
import RecordLink from '../components/RecordLink.vue';
import { useThread } from '../composables/useThread';
import { RECORD_COLLECTIONS } from '../paths';

// The page keys this part by the record's id. listed: the turn of the list the record stands on, which may follow from its escalation or its
// held decision and not from the record itself, so it goes before the history's own.
const props = defineProps<{ record: Pick<RecordReply, 'id' | 'kind' | 'related'>; listed?: Turn }>();
const { turn: read } = useThread(RECORD_COLLECTIONS[props.record.kind], props.record.id);
const turn = computed(() => props.listed ?? read.value);
const cause = computed(() => props.record.related.find((item) => item.id === turn.value?.record));
</script>

<template>
  <template v-if="turn">
    <Pill v-if="turn.whose !== 'nobody'" :status="turn.whose === 'owner' ? 'waits for you' : 'waits for the agent'" />
    <span v-if="turn.whose !== 'nobody' && cause">because of <RecordLink :target="cause" mono>{{ cause.id }}</RecordLink></span>
    <span v-if="turn.whose === 'nobody' && !turn.problem" class="order-last">nobody's turn</span>
    <span v-if="turn.problem" class="order-last basis-full text-ink wrap-anywhere">{{ turn.whose === 'nobody' ? 'Cannot tell whose turn it is' : 'Not certain whose turn it is' }}: {{ turn.problem }}</span>
  </template>
</template>
