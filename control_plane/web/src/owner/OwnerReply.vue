<script setup lang="ts">
// The owner's reply to one record, inside the page that shows it: compose, confirm what the CLI's dry run says it will
// write, then the outcome. The confirm token lives only in this form's state, so leaving the page drops it.
import { computed, inject, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ownerTargetResource, preview, write, type CliResult } from '../api/owner';
import Box from '../components/Box.vue';
import Facts from '../components/Facts.vue';
import Note from '../components/Note.vue';
import TextLink from '../components/TextLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useResource } from '../composables/useResource';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { UNLOCK_PATH, WAITING_PATH } from '../paths';
import { OWNER_LINK_LOOK, PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK, WORDS_BOX_LOOK } from './ownerLooks';
import {
  ANSWER_WORDS, bindingLine, CHOICE_LABELS, CLOSED_LINES, failedWriteSentence, leavesOutcomeUnknown, NO_ANSWER_BOX_LABEL, NO_ANSWER_HEADING, NO_RECOMMENDATION_LINE,
  readOnlyLine, refusalSentence, STOPPED_LINE, VERDICT_WORDS, WORDS_MAX_LENGTH,
} from './ownerSentences';
import {
  actionFields, LIST_SEPARATOR, previewRows, replyOffer, takesWords, type ActionFields, type ConfirmRow, type ReplyChoice,
} from './replyOffer';
import VerdictButtons from './VerdictButtons.vue';

type Step =
  | { readonly name: 'compose' }
  | { readonly name: 'confirm'; readonly fields: ActionFields; readonly confirm: string; readonly rows: readonly ConfirmRow[] }
  | { readonly name: 'not-written'; readonly rows: readonly ConfirmRow[] }
  | { readonly name: 'unknown'; readonly rows: readonly ConfirmRow[] }
  | { readonly name: 'result'; readonly result: CliResult };

// A sent write's step is its outcome, and no read after it takes its place.
const SENT_STEPS: ReadonlySet<Step['name']> = new Set<Step['name']>(['not-written', 'unknown', 'result']);
// decidable: whether to say why there is no form while the server cannot be asked; nextLink: whether an outcome links the Waiting list.
// compact: a digest card's form, with the three verdict buttons in place of the compose boxes and their heading.
const props = withDefaults(defineProps<{ id: string; decidable: boolean; nextLink?: boolean; compact?: boolean }>(), { nextLink: true });
// sent: a write is about to be posted, so the page keeps this record shown whatever its next reads say; written: all of it landed;
// unanswered: it may have landed, in part or whole.
const emit = defineEmits<{ sent: []; written: []; unanswered: [] }>();
const route = useRoute();
const { access, session, problem: ownerReadFailure, onOwnerHost, ownerOrigin, noteRefusal, canWrite } = useOwnerSession();
// The server is asked only on the owner host, with writes on and a live login; otherwise the state's one line stands.
const { value: target, problem: targetProblem } = useResource(() => ownerTargetResource(props.id), canWrite);
const offer = computed(() => (target.value ? replyOffer(target.value) : undefined));
const replyWords = computed(() => (target.value?.verdict ? VERDICT_WORDS : ANSWER_WORDS));
const ownAddress = computed(() => `${ownerOrigin}${route.fullPath}`);
// A refused target read says why in the owner's words; a server that is down, in the app's, unless the frame already says it.
const readRefusal = computed(() => (targetProblem.value?.kind === 'refused' ? refusalSentence(targetProblem.value, ownerOrigin) : undefined));
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const readProblem = computed(() => (targetProblem.value?.kind === 'server-down' ? unlessFrameSays(targetProblem.value, frameSentence?.value) : undefined));
// A failed access or login read is the one reason a record the owner decides on shows no form.
const ownerReadProblem = computed(() => unlessFrameSays(ownerReadFailure.value, frameSentence?.value));
const step = ref<Step>({ name: 'compose' });
const ownWords = ref('');
const refusal = ref<string>();
const sending = ref(false);
// A target read refused for an ended login makes every part read the login again, as a refused post does.
watch(targetProblem, (problem) => {
  if (problem !== undefined) noteRefusal(problem);
});
// A confirm and its token end with the access it was made under, so access coming back shows a new compose step; a preview
// answered after the access ended is dropped as it arrives.
watch([canWrite, () => step.value.name], ([can, stepName]) => {
  if (!can && stepName === 'confirm') backToCompose();
});
const sent = computed(() => SENT_STEPS.has(step.value.name));
// The server's target read decides whether there is a form: a refusal or a 404 leaves none; a server that is down, the last one read.
const offered = computed(() => canWrite.value && target.value !== undefined
  && (targetProblem.value === undefined || targetProblem.value.kind === 'server-down'));
const heading = computed(() => {
  switch (step.value.name) {
    case 'compose':
      return replyWords.value.heading;
    case 'confirm':
      return 'Confirm';
    case 'not-written':
      return 'Not written';
    case 'unknown':
      return NO_ANSWER_HEADING;
    case 'result':
      return step.value.result.status === 'stopped' ? 'Stopped part-way' : 'Written';
  }
});

async function previewChoice(choice: ReplyChoice): Promise<void> {
  const shown = target.value;
  const csrf = session.value?.csrf;
  if (sending.value || !shown || !csrf) return;
  sending.value = true;
  refusal.value = undefined;
  const fields = actionFields(shown, choice, ownWords.value);
  const result = await preview({ ...fields, csrf });
  sending.value = false;
  if (!result.ok) {
    refusal.value = refusalSentence(result.problem, ownerOrigin);
    noteRefusal(result.problem, ownerTargetResource(props.id).key);
    return;
  }
  // A card shows only the title and the plain line, so its confirm step gives the statement itself, as read with the tag that is posted.
  const statementRows: readonly ConfirmRow[] = props.compact ? [{ name: 'You decide on', value: shown.bound_text }] : [];
  step.value = { name: 'confirm', fields, confirm: result.value.confirm, rows: [...statementRows, ...previewRows(shown, choice, result.value.result)] };
}

function previewApprove(): void {
  if (offer.value?.open && offer.value.approve) void previewChoice(offer.value.approve);
}

// `sending` turns a second click into nothing before the first one's answer, so a double click sends one write.
async function writeIt(): Promise<void> {
  const current = step.value;
  const csrf = session.value?.csrf;
  if (sending.value || current.name !== 'confirm' || !csrf) return;
  sending.value = true;
  refusal.value = undefined;
  emit('sent');
  const result = await write({ ...current.fields, csrf, confirm: current.confirm });
  sending.value = false;
  if (!result.ok) {
    const unknown = leavesOutcomeUnknown(result.problem);
    refusal.value = failedWriteSentence(result.problem, ownerOrigin);
    noteRefusal(result.problem, ownerTargetResource(props.id).key);
    step.value = { name: unknown ? 'unknown' : 'not-written', rows: current.rows };
    if (unknown) emit('unanswered');
    return;
  }
  step.value = { name: 'result', result: result.value };
  if (result.value.status === 'written') emit('written');
  else emit('unanswered');
}

function backToCompose(): void {
  refusal.value = undefined;
  step.value = { name: 'compose' };
}
</script>

<template>
  <template v-if="sent || offered">
    <h2 v-if="!compact || step.name !== 'compose'">{{ heading }}</h2>
    <Note v-if="readProblem">{{ readProblem }}</Note>
    <Box v-if="step.name === 'unknown'">
      <template #label>{{ NO_ANSWER_BOX_LABEL }}</template>
      <Facts :rows="step.rows"><template #value="{ row }">{{ row.value }}</template></Facts>
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
      <div v-if="nextLink" class="mt-3 flex flex-wrap gap-2"><TextLink :to="WAITING_PATH" :look="PRIMARY_BUTTON_LOOK">Waiting for you</TextLink></div>
    </Box>
    <Box v-else-if="step.name === 'result'">
      <template #label>{{ heading }}</template>
      <p v-if="step.result.status === 'stopped'" class="m-0 mb-2"><b>{{ STOPPED_LINE }}</b> {{ step.result.reason }}</p>
      <ul class="m-0 pl-5"><li v-for="written in step.result.records" :key="`${written.step} ${written.id}`">{{ written.step }} {{ written.id }} {{ written.commit }}</li></ul>
      <p class="m-0 mt-2">Commits: {{ step.result.commits.join(LIST_SEPARATOR) }}</p>
      <p v-if="step.result.released.length" class="m-0 mt-2">Released: {{ step.result.released.join(LIST_SEPARATOR) }}</p>
      <p v-if="step.result.answered.length" class="m-0 mt-2">Answered: {{ step.result.answered.join(LIST_SEPARATOR) }}</p>
      <p class="m-0 mt-2 text-muted">Helm will post: {{ step.result.echo }}</p>
      <div v-if="nextLink" class="mt-3 flex flex-wrap gap-2"><TextLink :to="WAITING_PATH" :look="PRIMARY_BUTTON_LOOK">Next item</TextLink></div>
    </Box>
    <Box v-else-if="step.name === 'not-written' || (step.name === 'confirm' && offer?.open)">
      <template #label>{{ step.name === 'confirm' ? 'You are about to write, as the owner via control plane' : 'Nothing was written' }}</template>
      <Facts :rows="step.rows"><template #value="{ row }">{{ row.value }}</template></Facts>
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <button v-if="step.name === 'confirm'" type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="writeIt">Write it</button>
        <button type="button" :class="QUIET_BUTTON_LOOK" :disabled="sending" @click="backToCompose">{{ step.name === 'confirm' ? 'Back' : 'Preview again' }}</button>
      </div>
    </Box>
    <Note v-else-if="offer && !offer.open">{{ CLOSED_LINES[offer.reason] }}</Note>
    <template v-else-if="compact && offer?.open">
      <VerdictButtons v-model="ownWords" :sending="sending" @choose="previewChoice" />
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
    </template>
    <template v-else-if="target && offer?.open">
      <Box v-if="offer.approve">
        <template #label>{{ replyWords.approveBox }}</template>
        {{ target.bound_text }}
        <div class="mt-3"><button type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="previewApprove">{{ CHOICE_LABELS[offer.approve] }}</button></div>
      </Box>
      <Note v-else>{{ NO_RECOMMENDATION_LINE }}</Note>
      <Box>
        <template #label>{{ replyWords.ownLabel }}</template>
        <textarea v-model="ownWords" name="words" :maxlength="WORDS_MAX_LENGTH" :aria-label="replyWords.ownLabel" :class="WORDS_BOX_LOOK"></textarea>
        <div class="mt-3 flex flex-wrap gap-2">
          <button v-for="(choice, place) in offer.own" :key="choice" type="button" :class="place === 0 ? PRIMARY_BUTTON_LOOK : QUIET_BUTTON_LOOK"
            :disabled="sending || (takesWords(choice) && !ownWords.trim())" @click="previewChoice(choice)">{{ CHOICE_LABELS[choice] }}</button>
        </div>
      </Box>
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
      <p class="m-0 mt-3 text-[13px] text-muted">{{ replyWords.hint }}</p>
      <p class="m-0 mt-1 text-[12px] text-faint">{{ bindingLine(target) }}</p>
    </template>
  </template>
  <template v-else-if="!canWrite">
    <template v-if="decidable">
      <Note v-if="access?.writes === 'off'">{{ readOnlyLine(access.env_file) }}</Note>
      <Note v-else-if="access && !onOwnerHost">
        Owner actions work only on the owner host. Open this reply there: <a :href="ownAddress" :class="OWNER_LINK_LOOK">{{ ownAddress }}</a>.
      </Note>
      <Note v-else-if="session?.state === 'locked'">Locked. <TextLink :to="UNLOCK_PATH">Unlock</TextLink> to answer here.</Note>
      <Note v-else-if="ownerReadProblem">{{ ownerReadProblem }}</Note>
    </template>
  </template>
  <Note v-else-if="readRefusal">{{ readRefusal }}</Note>
  <Note v-else-if="refusal">{{ refusal }}</Note>
  <Note v-else-if="compact && targetProblem?.kind === 'not-found'">This decision no longer waits for your verdict. Nothing was written from this card.</Note>
  <Note v-else-if="readProblem">{{ readProblem }}</Note>
</template>
