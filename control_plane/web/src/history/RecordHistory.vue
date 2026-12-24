<script setup lang="ts">
// A record's history under its Details, oldest first: what was said, tried and changed, neighbouring steps folded, the older entries a
// press away; and Post, the owner's field for a comment. Every word in it is somebody's text, drawn as text.
import { useMutation, useQueryClient } from '@tanstack/vue-query';
import { computed, inject, ref, watch } from 'vue';
import { newTurnId, postChange, wordsFit, type OwnerComment } from '../api/owner';
import { threadKey, WAITING_KEY, type RecordReply, type ThreadEntry } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, HEADING_COUNT_LOOK, ROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import RecordLink from '../components/RecordLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useThread } from '../composables/useThread';
import { readTime } from '../frame';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { WORDS_BOX_LOOK } from '../owner/ownerLooks';
import { commentLine, TOO_LONG_LINE, writeOutcome } from '../owner/ownerSentences';
import { RECORD_COLLECTIONS } from '../paths';
import type { PrLinking } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import { changeOf, rowsOf } from './historyRows';

const props = defineProps<{ record: Pick<RecordReply, 'id' | 'kind'>; linking: PrLinking }>();
// sent: the field holds words, so a list that shows this record keeps it shown whatever its next reads say. settled: it is empty again.
const emit = defineEmits<{ sent: []; settled: [] }>();
const HISTORY_UNREAD = 'The history could not be read. Reload the page to try again.';
// What stands out beside the words: the owner's own, and what of an agent's must not be passed over.
const EDGE_LOOKS: Readonly<Record<string, string>> = { question: 'border-s-amber', error: 'border-s-red' };
const KIND_LOOKS: Readonly<Record<string, string>> = { question: 'font-bold text-s-amber', error: 'font-bold text-s-red' };
const OLDER_LOOK = `mt-2 ${BTN_BASE} ${BTN_LOOKS.plain}`;
const POST_LOOK = `${BTN_BASE} ${BTN_LOOKS.plain} disabled:opacity-35 ${FOCUS_LOOK}`;
const REFUSED_CHARACTER = /[^\P{Cc}\n\r\t]/gu;  // control characters, most of which the server refuses; a paste can bring one in unseen
// The screen keys this part by the record's id, so one instance reads one record.
const collection = RECORD_COLLECTIONS[props.record.kind];
const { entries, total, turn, named, problem, hasOlder, loadOlder } = useThread(collection, props.record.id);
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const problemLine = computed(() => (problem.value?.kind === 'server-down'
  ? unlessFrameSays(problem.value, frameSentence?.value)
  : problem.value && HISTORY_UNREAD));

const rows = computed(() => rowsOf(entries.value));
const earlier = computed(() => (total.value ?? 0) - entries.value.length);
function edgeOf(entry: ThreadEntry): string {
  return entry.author.kind === 'owner' && entry.entry_kind !== 'status' ? 'border-accent' : EDGE_LOOKS[entry.entry_kind] ?? 'border-transparent';
}

const queryClient = useQueryClient();
const { session, canWrite, ownerOrigin, loginRenewed, noteRefusal } = useOwnerSession();
const typed = ref('');
const text = computed(() => typed.value.replace(REFUSED_CHARACTER, ' ').trim());
// The id of each text sent and not yet written: harness writes one id once and keeps its first words, so a text goes out again under its own.
const turnIds = new Map<string, string>();
const draft = computed<OwnerComment>(() => ({ kind: 'comment', record_id: props.record.id, turn_id: turnIds.get(text.value) ?? newTurnId(), text: text.value }));
const tooLong = computed(() => canWrite.value && !wordsFit(text.value));
// No mutation key: useStatusMoves reads every running change under its own key as a status move.
const { mutate: send, isPending: sending, data: outcome } = useMutation({
  mutationFn: (words: OwnerComment) => {
    turnIds.set(words.text, words.turn_id);
    return postChange(words, session.value?.csrf ?? '');
  },
  onSuccess: (reply, words) => {
    if (!reply.ok) noteRefusal(reply.problem);
    else if (reply.value.status === 'written') {
      turnIds.delete(words.text);
      typed.value = '';
    }
  },
  onSettled: () => {
    void queryClient.invalidateQueries({ queryKey: WAITING_KEY });  // a comment passes the turn; the line waits for the history alone
    return queryClient.invalidateQueries({ queryKey: threadKey(collection, props.record.id) });
  },
});
watch(() => text.value !== '', (holdsWords) => {
  if (holdsWords) emit('sent');
  else emit('settled');
});
// A written outcome speaks of words that left the field: under new ones it would read as theirs.
const writtenUnderNewWords = computed(() => typed.value !== '' && outcome.value !== undefined && writeOutcome(outcome.value) === 'written');
const line = computed(() => [
  tooLong.value ? TOO_LONG_LINE : '',
  // Unlocking, which the refusal's own sentence asks for, is no longer needed, and a reload would drop the words.
  loginRenewed(outcome.value) ? 'Nothing was written. Your login is live again: press Post to send these words.'
    : outcome.value && !writtenUnderNewWords.value ? commentLine(outcome.value, ownerOrigin) : '',
  typed.value && !canWrite.value ? 'Unlock in another tab; leaving this page drops these words.' : '',
].filter(Boolean).join(' '));
</script>

<template>
  <section aria-label="History">
    <h2>History<span v-if="total !== undefined" :class="HEADING_COUNT_LOOK">{{ total }}</span></h2>
    <Note v-if="problemLine">{{ problemLine }}</Note>
    <Note v-if="total === 0 && !problem">Nothing has happened here yet.</Note>
    <button v-if="hasOlder" type="button" :class="OLDER_LOOK" @click="loadOlder">{{ earlier }} earlier {{ earlier === 1 ? 'entry' : 'entries' }}</button>
    <ol class="m-0 mt-3 list-none p-0">
      <li v-for="{ first, steps } in rows" :key="first.id" :class="['mb-3.5 border-l-[3px] pl-3.5', edgeOf(first)]">
        <details v-if="steps.length" class="text-[13px] text-muted">
          <summary class="cursor-pointer wrap-anywhere"><template v-if="first.author.agent">Agent · </template>{{ first.author.label }} · {{ steps.length === 1 ? '1 step' : `${steps.length} steps` }}</summary>
          <ul class="mt-1.5 mb-0 pl-5">
            <li v-for="step in steps" :key="step.id" class="whitespace-pre-wrap wrap-anywhere"><RecordText :text="step.text" :named="named" :linking="linking" /></li>
          </ul>
        </details>
        <template v-else>
          <div :class="[ROW_LOOK, 'wrap-anywhere']">
            <span v-if="first.author.agent">Agent</span>
            <b :class="first.entry_kind === 'status' ? 'font-normal' : 'font-semibold text-strong'">{{ first.author.label }}</b>
            <span v-if="first.entry_kind === 'status'">{{ changeOf(first) }}</span>
            <span v-else-if="first.entry_kind !== 'comment'" :class="KIND_LOOKS[first.entry_kind]">{{ first.entry_kind }}</span>
            <span v-if="first.verdict">{{ first.verdict }}</span>
            <RecordLink v-if="first.decision" :target="{ kind: 'decision', id: first.decision }" mono>{{ first.decision }}</RecordLink>
            <span>{{ readTime(first.at) }}</span>
          </div>
          <p v-if="first.picked" class="m-0 mt-1 line-clamp-2 font-semibold text-strong wrap-anywhere">{{ first.picked.letter }}. <RecordText :text="first.picked.text" :named="named" :linking="linking" /></p>
          <p v-if="first.entry_kind !== 'status' && first.text" class="m-0 mt-1 max-w-[76ch] whitespace-pre-wrap wrap-anywhere">
            <RecordText :text="first.text" :named="named" :linking="linking" />
          </p>
        </template>
      </li>
    </ol>
    <template v-if="canWrite || typed">
      <textarea v-model="typed" aria-label="Your comment" placeholder="Your comment" :readonly="sending" :class="`${WORDS_BOX_LOOK} read-only:opacity-50`" />
      <div :class="[ROW_LOOK, 'mt-2']">
        <button type="button" :class="POST_LOOK" :disabled="!canWrite || sending || !text || tooLong" @click="send(draft)">Post</button>
        <span>Closes nothing.<template v-if="turn?.problem === null"> The turn passes to the agent.</template></span>
      </div>
    </template>
    <p aria-live="polite" class="m-0 mt-2 text-[13px] text-ink">{{ line }}</p>
  </section>
</template>
