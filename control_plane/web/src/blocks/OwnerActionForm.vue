<script setup lang="ts">
// The owner's answer to one waiting item, in four stages: the offer, the preview of exactly what would be written, the write on
// confirmation, and what happened. The server checks every step again; this block only shows what it answers.
import { useQueryClient } from '@tanstack/vue-query';
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import type { ApiError } from '../api/client';
import { preview, reply, type CliResult, type OwnerFields, type PreviewView } from '../api/owner';
import ActionRow from '../components/ActionRow.vue';
import Box from '../components/Box.vue';
import Btn from '../components/Btn.vue';
import Facts from '../components/Facts.vue';
import Hint from '../components/Hint.vue';
import { WORDS_FIELD_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import OwnBox from '../components/OwnBox.vue';
import RecordLinks from '../components/RecordLinks.vue';
import ReplyFrame from '../components/ReplyFrame.vue';
import TextLink from '../components/TextLink.vue';
import Technical from '../components/Technical.vue';
import TokenText from '../components/TokenText.vue';
import WordsLabel from '../components/WordsLabel.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { ABOUT_TO_WRITE, NO_RECOMMENDATION_LINE, STOPPED_LINE } from '../ownerSentences';
import { recordPath, WAITING_PATH } from '../paths';
import { actionFields, boxesOwnText, ownText, previewRows, questionRefs, refusalNote, replyOffer, replyTarget, type Choice } from './ownerReply';
import type { WaitingItem } from './waitingTypes';

type Stage =
  | { readonly kind: 'offer' }
  | { readonly kind: 'confirming'; readonly choice: Choice; readonly fields: OwnerFields; readonly view: PreviewView }
  | { readonly kind: 'done'; readonly result: CliResult }
  | { readonly kind: 'refused'; readonly error: ApiError };

const props = defineProps<{ item: WaitingItem; prUrlBase: string | null }>();
const MAX_WORDS = 2000;
const { session } = useOwnerSession();
const queryClient = useQueryClient();
const router = useRouter();
const offer = computed(() => replyOffer(props.item));
const target = computed(() => replyTarget(props.item));
const stage = ref<Stage>({ kind: 'offer' });
const words = ref('');
const busy = ref(false);  // one request at a time: a second click while one is out sends nothing
const ownForm = ref<HTMLFormElement>();
const refusal = computed(() => (stage.value.kind === 'refused' ? refusalNote(props.item, stage.value.error) : { heading: '', text: '' }));

// The record page hides the bound section only while the approve box shows it (the Python page drew the box with the offer alone).
// No emit on unmount: a re-keyed form's old unmount would run after the new form said true and show the section twice.
const emit = defineEmits<{ ownBox: [shown: boolean] }>();
const boxShown = computed(() => session.value?.state === 'unlocked' && stage.value.kind === 'offer' && boxesOwnText(props.item));
watch(boxShown, (shown) => emit('ownBox', shown), { immediate: true });

async function ask(choice: Choice, withWords: boolean): Promise<void> {
  if (busy.value || (withWords && !ownForm.value?.reportValidity())) return;
  const fields = { ...actionFields(props.item, choice, withWords ? words.value : ''), csrf: session.value?.csrf ?? '' };
  busy.value = true;
  const result = await preview(fields);
  busy.value = false;
  stage.value = result.ok ? { kind: 'confirming', choice, fields, view: result.envelope.view } : { kind: 'refused', error: result.error };
}

async function write(): Promise<void> {
  if (busy.value || stage.value.kind !== 'confirming') return;
  const { fields, view } = stage.value;
  busy.value = true;
  const result = await reply({ ...fields, confirm: view.confirm });
  busy.value = false;
  stage.value = result.ok ? { kind: 'done', result: result.envelope.view } : { kind: 'refused', error: result.error };
}

// The views are read again only as the owner leaves the result: read at once, the answered item would leave the record and the
// queue, and this panel with it, before the owner has read what was written. A panel that stays (the same record, an item still
// waiting after a stopped write) goes back to the offer, since the written result is not its state any more.
async function leaveFor(path: string): Promise<void> {
  await queryClient.invalidateQueries();
  await router.push(path);
  back();
}

function back(): void {
  stage.value = { kind: 'offer' };
}

// A refusal may mean the item changed or was answered elsewhere: the views are read again before the offer shows it.
async function backFromRefusal(): Promise<void> {
  await queryClient.invalidateQueries();
  back();
}
</script>

<template>
  <template v-if="session && session.state !== 'off'">
    <ReplyFrame v-if="session.state === 'locked'">
      <Note>Locked. <TextLink :to="session.unlock_url">Unlock</TextLink> to answer here.</Note>
    </ReplyFrame>
    <template v-else-if="stage.kind === 'offer'">
      <ReplyFrame v-if="offer.kind === 'closed'" :heading="offer.heading"><Note>{{ offer.why }}</Note></ReplyFrame>
      <ReplyFrame v-else :heading="offer.heading">
        <Box v-if="offer.approve">
          <template #label>{{ offer.approve.label }}</template>
          <template #action>
            <Btn look="primary" type="button" :disabled="busy" @click="ask(offer.approve.choice, false)">{{ offer.approve.text }}</Btn>
          </template>
          <TokenText :tokens="ownText(item)" :pr-url-base="prUrlBase" />
        </Box>
        <Note v-else>{{ NO_RECOMMENDATION_LINE }}</Note>
        <OwnBox>
          <form ref="ownForm" @submit.prevent>
            <WordsLabel :text="offer.ownLabel">
              <textarea v-model="words" name="words" :maxlength="MAX_WORDS" required :class="WORDS_FIELD_LOOK"></textarea>
            </WordsLabel>
            <ActionRow>
              <Btn v-for="own in offer.ownChoices" :key="own.choice" :look="own.look" type="button" :disabled="busy" @click="ask(own.choice, true)">{{ own.text }}</Btn>
            </ActionRow>
          </form>
        </OwnBox>
        <Hint>{{ offer.hint }}</Hint>
        <Technical>{{ offer.binding }}</Technical>
      </ReplyFrame>
    </template>
    <ReplyFrame v-else-if="stage.kind === 'confirming'" heading="Confirm">
      <OwnBox>
        <p class="mt-0">{{ ABOUT_TO_WRITE }}</p>
        <Facts :rows="previewRows(item, stage.choice, stage.view)">
          <template #value="{ row }">
            <RecordLinks :records="row.records ?? []" />
            <template v-if="row.records && row.text"> · </template>
            <template v-if="row.text">{{ row.text }}</template>
            <ul v-if="row.files" class="m-0 pl-5"><li v-for="file in row.files" :key="file">{{ file }}</li></ul>
          </template>
        </Facts>
        <ActionRow>
          <Btn look="primary" type="button" :disabled="busy" @click="write">Write it</Btn>
          <Btn look="quiet" type="button" @click="back">Back</Btn>
        </ActionRow>
      </OwnBox>
    </ReplyFrame>
    <ReplyFrame v-else-if="stage.kind === 'done'" :heading="stage.result.status === 'stopped' ? 'Stopped part-way' : 'Written'">
      <OwnBox>
        <p v-if="stage.result.status === 'stopped'" class="mt-0"><b>{{ STOPPED_LINE }}</b> {{ stage.result.reason }}</p>
        <ul class="m-0 pl-5"><li v-for="record in stage.result.records ?? []" :key="record.id">{{ record.step }} {{ record.id }} {{ record.commit }}</li></ul>
        <p>Commits: {{ (stage.result.commits ?? []).join(', ') }}</p>
        <p v-if="(stage.result.released ?? []).length > 0">
          Released:
          <RecordLinks :records="questionRefs(stage.result.released)" />
        </p>
        <p v-if="(stage.result.answered ?? []).length > 0">
          Answered:
          <RecordLinks :records="questionRefs(stage.result.answered)" />
        </p>
        <p class="text-muted">Helm will post: {{ stage.result.echo }}</p>
        <ActionRow>
          <Btn look="primary" type="button" @click="leaveFor(WAITING_PATH)">Next item</Btn>
          <Btn type="button" @click="leaveFor(recordPath(target))">Back to {{ target.id }}</Btn>
        </ActionRow>
      </OwnBox>
    </ReplyFrame>
    <ReplyFrame v-else :heading="refusal.heading">
      <Note>{{ refusal.text }}</Note>
      <ActionRow><Btn look="quiet" type="button" @click="backFromRefusal">Back</Btn></ActionRow>
    </ReplyFrame>
  </template>
</template>
