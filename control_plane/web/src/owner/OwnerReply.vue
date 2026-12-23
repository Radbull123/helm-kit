<script setup lang="ts">
// The owner's reply to one record, inside the page that shows it: compose, confirm what the CLI's dry run says it will
// write, then the outcome in plain words, the codes under a closed Details. The confirm token lives only in this form's state, so
// leaving the page drops it.
import { useQueryClient } from '@tanstack/vue-query';
import { computed, inject, nextTick, ref, useTemplateRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ownerTargetResource, preview, WORDS_MAX_LENGTH, write } from '../api/owner';
import Box from '../components/Box.vue';
import Facts from '../components/Facts.vue';
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, STACKED_WHEN_NARROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import RecordLink from '../components/RecordLink.vue';
import TextLink from '../components/TextLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useResource } from '../composables/useResource';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { UNLOCK_PATH, WAITING_PATH } from '../paths';
import { NO_PR_LINKS, type PrLinking } from '../record/recordParts';
import type { SourcedText } from '../record/teamPick';
import TeamPick from '../record/TeamPick.vue';
import { OWNER_LINK_LOOK, PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK, WORDS_BOX_LOOK } from './ownerLooks';
import {
  ANSWER_WORDS, CHOICE_LABELS, CLOSED_LINES, isCliRefusal, OWN_WORDS_BUTTON, OWN_WORDS_LABEL, readOnlyLine, refusalSentence, replyOutcome, VERDICT_WORDS, type ReplyOutcome,
} from './ownerSentences';
import {
  actionFields, previewRows, replyOffer, resultRows, shownRows, takesWords, type ActionFields, type ConfirmRow, type ReplyChoice, type VerdictChoice,
} from './replyOffer';
import VerdictButtons from './VerdictButtons.vue';

const OWN_WORDS_LOOK = `${BTN_BASE} ${BTN_LOOKS.plain} ${FOCUS_LOOK}`;

interface ReplyRows {
  readonly rows: readonly ConfirmRow[];
  readonly details: readonly ConfirmRow[];
}
// A sent write's step is its outcome, and no read after it takes its place. finishOn: the question whose own page alone can finish the answer.
type Step =
  | { readonly name: 'compose' }
  | ({ readonly name: 'confirm'; readonly choice: ReplyChoice; readonly fields: ActionFields; readonly confirm: string } & ReplyRows)
  | ({ readonly name: 'sent'; readonly outcome: ReplyOutcome; readonly finishOn?: string } & ReplyRows);

// decidable: whether to say why there is no form while the server cannot be asked; nextLink: whether an outcome links the Waiting list.
// compact: a digest card's form, with the three verdict buttons in place of the compose boxes and their heading.
// pick, options, escalatedAs: the team's pick, the options and the open escalation, as the page's own read holds them; while the form is
// offered the target read goes before them, so the text shown and the tag sent come from one reply.
const props = withDefaults(defineProps<{
  id: string; decidable: boolean; nextLink?: boolean; compact?: boolean; pick?: SourcedText | null; options?: SourcedText | null; escalatedAs?: string | null; linking?: PrLinking;
}>(), { nextLink: true, pick: null, options: null, escalatedAs: null, linking: () => NO_PR_LINKS });
// sent: the form holds the owner's words or is about to hold what became of a reply, so the page keeps this record shown whatever its
// next reads say; settled: the write landed, or may have, and the form offers nothing more to send.
const emit = defineEmits<{ sent: []; settled: [] }>();
const route = useRoute();
const queryClient = useQueryClient();
const outcomeHeading = useTemplateRef<HTMLHeadingElement>('outcomeHeading');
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
const writing = ref(false);
const openedVerdict = ref<VerdictChoice>();  // the digest card's open words box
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
// A login that is live again leaves no line that says it has ended.
watch(canWrite, (can) => {
  if (can) refusal.value = undefined;
});
// Words he typed keep their record in view, though a list may drop it meanwhile.
watch(() => ownWords.value.trim() !== '', (typed) => {
  if (typed) emit('sent');
});
// The server's target read decides whether there is a form: a refusal or a 404 leaves none; a server that is down, the last one read.
const offered = computed(() => canWrite.value && target.value !== undefined
  && (targetProblem.value === undefined || targetProblem.value.kind === 'server-down'));
// The record the reply binds to, worked out once: what the block shows, lists and links follows from it. With no form it is the question's
// open escalation, whose text this page may not hold, or else the record whose text the page read.
const bound = computed(() => {
  const live = offered.value ? target.value : undefined;
  const id = live?.bound_id ?? props.escalatedAs ?? props.pick?.source.id ?? props.id;
  return {
    text: live?.bound_text ?? (props.pick?.source.id === id ? props.pick.text : null),
    // A letter names an option of the bound record alone; a verdict, which is on a decision, picks no letter.
    options: (live ? live.verdict : props.pick?.source.kind === 'decision') || props.options?.source.id === id ? props.options : null,
    escalation: !live ? props.escalatedAs : live.bound_kind === 'escalation' && id !== props.id ? id : null,
  };
});
const heading = computed(() => {
  switch (step.value.name) {
    case 'compose':
      return replyWords.value.heading;
    case 'confirm':
      return 'Confirm';
    case 'sent':
      return step.value.outcome.heading;
  }
});

// Once harness owner ran, or refused because memory is not what the page shows, all of the page is read again. Nothing waits for these
// reads, so a slow one holds no button.
function readAgain(): void {
  void queryClient.invalidateQueries();
}

// The button he pressed is gone, so the focus goes to the outcome's heading; it is never taken from where he works meanwhile.
async function focusOutcome(): Promise<void> {
  await nextTick();
  if (document.activeElement === document.body) outcomeHeading.value?.focus({ preventScroll: true });  // and the page does not jump
}

async function previewChoice(choice: ReplyChoice): Promise<void> {
  const shown = target.value;
  const csrf = session.value?.csrf;
  if (sending.value || !shown || !csrf) return;
  sending.value = true;
  refusal.value = undefined;
  const words = ownWords.value;  // what is posted, whatever is typed while the preview is on its way
  const fields = actionFields(shown, choice, words);
  const result = await preview({ ...fields, csrf });
  sending.value = false;
  if (!result.ok) {
    refusal.value = refusalSentence(result.problem, ownerOrigin);
    noteRefusal(result.problem);
    if (isCliRefusal(result.problem)) {
      emit('sent');
      readAgain();
    }
    return;
  }
  const { confirm, result: said } = result.value;
  step.value = { name: 'confirm', choice, fields, confirm, rows: shownRows(shown, choice, words.trim(), said), details: previewRows(shown, choice, said) };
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
  emit('sent');
  const result = await write({ ...current.fields, csrf, confirm: current.confirm });
  sending.value = false;
  const outcome = replyOutcome(current.choice, result, ownerOrigin);
  const details = result.ok ? [...current.details, ...resultRows(result.value)] : current.details;  // a refusal's reason is the outcome's sentence
  // The saved decision closed the escalation this page shows, so its form is gone once the page is read again.
  const answered = current.fields.kind === 'answer' && current.fields.question_id !== props.id ? current.fields.question_id : undefined;
  step.value = { name: 'sent', outcome, finishOn: outcome.again && outcome.decision ? answered : undefined, rows: current.rows, details };
  void focusOutcome();
  if (!outcome.again) emit('settled');
  if (!result.ok) noteRefusal(result.problem);
  if (result.ok || !outcome.again || isCliRefusal(result.problem)) readAgain();
}

function backToCompose(): void {
  refusal.value = undefined;
  step.value = { name: 'compose' };
}
</script>

<template>
  <!-- In the compose step only: the confirm step and the outcome carry the decided text in their own rows. -->
  <TeamPick v-if="pick && step.name === 'compose'" :text="bound.text" :named="pick.source" :options="bound.options" :escalation="bound.escalation" :linking="linking" />
  <template v-if="step.name === 'sent' || offered">
    <h2 v-if="!compact || step.name !== 'compose'" ref="outcomeHeading" tabindex="-1">{{ heading }}</h2>
    <Note v-if="readProblem">{{ readProblem }}</Note>
    <template v-if="step.name === 'sent' || (step.name === 'confirm' && offer?.open)">
      <template v-if="step.name === 'sent'">
        <p :role="step.outcome.heading === 'Recorded' ? 'status' : 'alert'" class="m-0 text-ink">{{ step.outcome.sentence }}</p>
        <p v-if="step.outcome.decision" class="m-0 mt-2"><RecordLink :target="{ kind: 'decision', id: step.outcome.decision }">Open the decision</RecordLink></p>
        <p v-if="step.finishOn" class="m-0 mt-2"><RecordLink :target="{ kind: 'question', id: step.finishOn }">Open the question</RecordLink></p>
      </template>
      <Box v-if="heading !== 'Recorded'">
        <template #label>{{ step.name === 'confirm' ? replyWords.heading : 'What you sent' }}</template>
        <Facts :rows="step.rows" :class="STACKED_WHEN_NARROW_LOOK"><template #value="{ row }">{{ row.value }}</template></Facts>
      </Box>
      <details class="mt-3 whitespace-pre-wrap">
        <summary :class="['mb-2 cursor-pointer text-[13px] text-muted', FOCUS_LOOK]">Details</summary>
        <Facts :rows="step.details" :class="STACKED_WHEN_NARROW_LOOK"><template #value="{ row }">{{ row.value }}</template></Facts>
      </details>
      <div class="mt-3 flex flex-wrap gap-2">
        <button v-if="step.name === 'confirm'" type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="writeIt">Record it</button>
        <button v-if="step.name === 'confirm' || (step.outcome.again && !step.finishOn)" type="button" :class="QUIET_BUTTON_LOOK" :disabled="sending" @click="backToCompose">{{ step.name === 'confirm' ? 'Back' : 'Preview again' }}</button>
        <TextLink v-else-if="nextLink" :to="WAITING_PATH" :look="PRIMARY_BUTTON_LOOK">{{ heading === 'Recorded' ? 'Next item' : 'Waiting for you' }}</TextLink>
      </div>
    </template>
    <Note v-else-if="offer && !offer.open">{{ CLOSED_LINES[offer.reason] }}</Note>
    <template v-else-if="compact && offer?.open">
      <VerdictButtons v-model="ownWords" v-model:opened="openedVerdict" :sending="sending" @choose="previewChoice" />
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
    </template>
    <template v-else-if="target && offer?.open">
      <div class="mt-3 flex flex-wrap gap-2">
        <button v-if="offer.approve" type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="previewApprove">{{ CHOICE_LABELS[offer.approve] }}</button>
        <button type="button" :class="OWN_WORDS_LOOK" :aria-expanded="writing" @click="writing = !writing">{{ OWN_WORDS_BUTTON }}</button>
      </div>
      <Box v-if="writing">
        <template #label>{{ OWN_WORDS_LABEL }}</template>
        <textarea v-model="ownWords" name="words" :maxlength="WORDS_MAX_LENGTH" :aria-label="OWN_WORDS_LABEL" :class="WORDS_BOX_LOOK"></textarea>
        <div class="mt-3 flex flex-wrap gap-2">
          <button v-for="(choice, place) in offer.own" :key="choice" type="button" :class="place === 0 ? PRIMARY_BUTTON_LOOK : QUIET_BUTTON_LOOK"
            :disabled="sending || (takesWords(choice) && !ownWords.trim())" @click="previewChoice(choice)">{{ CHOICE_LABELS[choice] }}</button>
        </div>
        <p class="m-0 mt-3 text-[13px] text-muted">{{ replyWords.hint }}</p>
      </Box>
      <p v-if="refusal" role="alert" class="m-0 mt-3 text-ink">{{ refusal }}</p>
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
  <template v-else>
    <Note v-if="readRefusal">{{ readRefusal }}</Note>
    <Note v-else-if="refusal">{{ refusal }}</Note>
    <Note v-else-if="compact && targetProblem?.kind === 'not-found'">This decision no longer waits for your verdict. Nothing was written from this card.</Note>
    <Note v-else-if="readProblem">{{ readProblem }}</Note>
  </template>
  <!-- The form can close, lock or go while he types: with no form to hold them, his words stay in sight, to be copied. -->
  <Box v-if="ownWords.trim() && step.name !== 'sent' && !(offered && offer?.open)"><template #label>What you typed</template>{{ ownWords }}</Box>
</template>
