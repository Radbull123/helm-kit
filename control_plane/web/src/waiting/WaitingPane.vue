<script setup lang="ts">
// The opened waiting item: the steps to the list and to its neighbours, what the owner is asked, then the record as its own
// screen draws it, its rail stacked under the text.
import { computed, ref } from 'vue';
import { recordResource, settingsResource } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, BTN_SHAPE } from '../components/looks';
import RecordLink from '../components/RecordLink.vue';
import TextLink from '../components/TextLink.vue';
import { useResource } from '../composables/useResource';
import { RECORD_COLLECTIONS } from '../paths';
import RecordPanel from '../record/RecordPanel.vue';
import { NO_PR_LINKS, type PrLinking } from '../record/recordParts';
import WaitingAsk from './WaitingAsk.vue';
import { waitingHref, type WaitingChosen, type WaitingSteps } from './waitingView';

const props = defineProps<{ steps: WaitingSteps; chosen: WaitingChosen }>();
const emit = defineEmits<{ sent: [] }>();
const STEP_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
// In a wide window the list sits beside the item, so "← List" shows only in a narrow one.
const BACK_LOOK = `hidden max-wide:inline-block ${BTN_SHAPE} ${BTN_LOOKS.quiet}`;
const { value: settings } = useResource(settingsResource);
const linking = computed<PrLinking>(() => (settings.value
  ? { prUrlBase: settings.value.pr_url_base, prRepoName: settings.value.pr_repo_name }
  : NO_PR_LINKS));
// Once a reply was sent from the item, the list may drop it and keep only the snapshot, so its record is read at its own address.
const listedRecord = computed(() => props.steps.shown.record);
const repliedTo = ref<string>();
const { value: reread } = useResource(() => recordResource(RECORD_COLLECTIONS[listedRecord.value.kind], listedRecord.value.id),
  () => repliedTo.value === listedRecord.value.id);
const record = computed(() => (reread.value?.id === listedRecord.value.id ? reread.value : listedRecord.value));
function noteSent(): void {
  repliedTo.value = listedRecord.value.id;
  emit('sent');
}
const openHref = (id: string): string => waitingHref(props.chosen, { open: id });
</script>

<template>
  <section :aria-label="steps.shown.record.id" class="min-w-0">
    <div class="mb-[18px] flex flex-wrap items-center gap-1 text-[12.5px] text-muted">
      <TextLink :to="waitingHref(chosen, {})" :look="BACK_LOOK">← List</TextLink>
      <TextLink v-if="steps.previous" :to="openHref(steps.previous.record.id)" :look="STEP_LOOK" accesskey="p">↑ Previous</TextLink>
      <span v-else :class="STEP_LOOK" aria-disabled="true">↑ Previous</span>
      <TextLink v-if="steps.next" :to="openHref(steps.next.record.id)" :look="STEP_LOOK" accesskey="n">↓ Next</TextLink>
      <span v-else :class="STEP_LOOK" aria-disabled="true">↓ Next</span>
      <span class="mx-2 whitespace-nowrap">{{ steps.place }}</span>
      <RecordLink :target="steps.shown.record" class="ml-auto" mono>{{ steps.shown.record.id }} ↗</RecordLink>
    </div>
    <WaitingAsk :entry="steps.shown" :linking="linking" @sent="noteSent" />
    <RecordPanel :reply="record" :linking="linking" stacked />
  </section>
</template>
