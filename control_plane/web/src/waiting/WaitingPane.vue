<script setup lang="ts">
// The opened waiting item: the steps to the list and to its neighbours, then the record as its own screen draws it, the reply in
// it, its rail stacked under the text.
import { computed, ref, watch } from 'vue';
import { recordResource, settingsResource } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, BTN_SHAPE } from '../components/looks';
import Note from '../components/Note.vue';
import RecordLink from '../components/RecordLink.vue';
import TextLink from '../components/TextLink.vue';
import { useResource } from '../composables/useResource';
import RecordHistory from '../history/RecordHistory.vue';
import OwnerReply from '../owner/OwnerReply.vue';
import { RECORD_COLLECTIONS } from '../paths';
import RecordPanel from '../record/RecordPanel.vue';
import { NO_PR_LINKS, type PrLinking } from '../record/recordParts';
import RecordTurn from '../record/RecordTurn.vue';
import { escalatedAs } from '../record/teamPick';
import { approvedOf, heldOf, optionsOf, waitingHref, type WaitingChosen, type WaitingSteps } from './waitingView';

const props = defineProps<{ steps: WaitingSteps; chosen: WaitingChosen }>();
const emit = defineEmits<{ sent: []; settled: [] }>();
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
type Form = 'reply' | 'comment';
const unsettled = new Set<Form>();  // the forms whose words, or what became of them, are still the owner's to act on
function noteSent(form: Form): void {
  repliedTo.value = listedRecord.value.id;
  unsettled.add(form);
  emit('sent');
}
function noteSettled(form: Form): void {
  unsettled.delete(form);
  if (unsettled.size === 0) emit('settled');
}
// A reply form the owner has used stays, with the words and what became of them, though a later read may offer none; the next item starts anew.
const answering = ref(false);
watch(() => listedRecord.value.id, () => {
  answering.value = false;
  unsettled.clear();
});
function noteAnswering(): void {
  answering.value = true;
  noteSent('reply');
}
// An item with no place has left the list, so its history alone says whose turn it is now.
const listedTurn = computed(() => (props.steps.place ? props.steps.shown.turn : undefined));
// What the reply binds to, or an empty text where that record writes none; and a lead's answer the reply does not bind to.
const pick = computed(() => approvedOf(props.steps.shown) ?? { text: '', source: props.steps.shown.record });
const others = computed(() => {
  const held = heldOf(props.steps.shown);
  return held === null ? [] : [{ name: `Held answer ${held.source.id}`, ...held }];
});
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
    <RecordPanel :reply="record" :linking="linking" :others="others" stacked>
      <template #turn><RecordTurn :key="record.id" :record="record" :listed="listedTurn" /></template>
      <template #history><RecordHistory :key="record.id" :record="record" :linking="linking" @sent="noteSent('comment')" @settled="noteSettled('comment')" /></template>
      <!-- A reply is offered where one binds, and the pane's own Next moves on, so the form links no next item of its own. -->
      <OwnerReply v-if="steps.shown.bound || answering" :key="steps.shown.record.id" :id="steps.shown.record.id" decidable :next-link="false" :pick="pick"
        :options="optionsOf(steps.shown)" :escalated-as="escalatedAs(record)" :linking="linking" @sent="noteAnswering" @settled="noteSettled('reply')" />
      <Note v-else-if="listedTurn?.problem">You cannot answer here until this is put right.</Note>
    </RecordPanel>
  </section>
</template>
