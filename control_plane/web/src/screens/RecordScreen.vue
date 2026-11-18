<script setup lang="ts">
// One record at its kind's own address. Asked under another kind's collection, the address becomes the record's own, but only once
// the view shown is that record: the screen is reused from record to record, and useView keeps the last view while the next loads.
import { computed, watch } from 'vue';
import { useRouter } from 'vue-router';
import type { RecordCollection } from '../api/tokens';
import { recordView } from '../api/views';
import RecordPanel from '../blocks/RecordPanel.vue';
import { BTN_BASE, BTN_LOOKS, ROW_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useView } from '../composables/useView';
import { RECORD_COLLECTIONS, recordPath, WAITING_PATH } from '../paths';

const props = defineProps<{ collection: RecordCollection; id: string }>();
const router = useRouter();
const { view, meta, error } = useView(() => recordView(props.collection, props.id));
const BACK_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
const misplaced = computed(() => view.value !== undefined && view.value.id === props.id && RECORD_COLLECTIONS[view.value.kind] !== props.collection);

// replace, not push: the address of the wrong kind leaves no history entry.
watch(misplaced, (wrongKind) => {
  if (wrongKind && view.value) void router.replace(recordPath(view.value));
}, { immediate: true });
</script>

<template>
  <ScreenProblem :error="error" />
  <Page v-if="view && !misplaced">
    <div :class="[ROW_LOOK, 'mb-2']"><TextLink :to="WAITING_PATH" :look="BACK_LOOK">← Waiting for you</TextLink></div>
    <RecordPanel :view="view" :pr-url-base="meta?.pr_url_base ?? null" />
  </Page>
</template>
