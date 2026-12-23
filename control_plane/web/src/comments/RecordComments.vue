<script setup lang="ts">
// The last part of a record's page: its history, oldest first, with the older entries a press away, and the owner's field for a comment.
import { useMutation, useQueryClient } from '@tanstack/vue-query';
import { computed, inject, ref } from 'vue';
import { comment, formFits, newTurnId, type OwnerComment } from '../api/owner';
import { threadKey, type RecordReply } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, HEADING_COUNT_LOOK, ROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import { saysLoginGone, useOwnerSession } from '../composables/useOwnerSession';
import { useThread } from '../composables/useThread';
import { readTime } from '../frame';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { PRIMARY_BUTTON_LOOK, WORDS_BOX_LOOK } from '../owner/ownerLooks';
import { commentLine, TOO_LONG_LINE, writeOutcome } from '../owner/ownerSentences';
import { RECORD_COLLECTIONS } from '../paths';

const props = defineProps<{ record: Pick<RecordReply, 'id' | 'kind'> }>();
const COMMENTS_UNREAD = 'The comments could not be read. Reload the page to try again.';
const OLDER_LOOK = `mt-2 ${BTN_BASE} ${BTN_LOOKS.plain}`;
const REFUSED_CHARACTER = /[^\P{Cc}\n\r\t]/gu;  // control characters, most of which the server refuses; a paste can bring one in unseen
// The screen keys this part by the record's id, so one instance reads one record.
const collection = RECORD_COLLECTIONS[props.record.kind];
const { entries, total, problem, hasOlder, loadOlder } = useThread(collection, props.record.id);
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
const problemLine = computed(() => (problem.value?.kind === 'server-down'
  ? unlessFrameSays(problem.value, frameSentence?.value)
  : problem.value && COMMENTS_UNREAD));

const queryClient = useQueryClient();
const { session, canWrite, ownerOrigin, noteRefusal } = useOwnerSession();
const typed = ref('');
const text = computed(() => typed.value.replace(REFUSED_CHARACTER, ' ').trim());
// The id of each text sent and not yet written: harness writes one id once and keeps its first words, so a text goes out again under its own.
const turnIds = new Map<string, string>();
const draft = computed<OwnerComment>(() => ({ kind: 'comment', record_id: props.record.id, turn_id: turnIds.get(text.value) ?? newTurnId(), text: text.value }));
const tooLong = computed(() => canWrite.value && !formFits({ ...draft.value, csrf: session.value?.csrf ?? '' }, text.value));
// No mutation key: useStatusMoves reads every running change under its own key as a status move.
const { mutate: send, isPending: sending, data: outcome } = useMutation({
  mutationFn: (words: OwnerComment) => {
    turnIds.set(words.text, words.turn_id);
    return comment(words, session.value?.csrf ?? '');
  },
  onSuccess: (reply, words) => {
    if (!reply.ok) noteRefusal(reply.problem);
    else if (reply.value.status === 'written') {
      turnIds.delete(words.text);
      typed.value = '';
    }
  },
  onSettled: () => queryClient.invalidateQueries({ queryKey: threadKey(collection, props.record.id) }),
});
// Unlocking or reloading, which the refusal's own sentence asks for, is no longer needed, and a reload would drop the words.
const loginRenewed = computed(() => canWrite.value && outcome.value?.ok === false && saysLoginGone(outcome.value.problem));
// A written outcome speaks of words that left the field: under new ones it would read as theirs.
const writtenUnderNewWords = computed(() => typed.value !== '' && outcome.value !== undefined && writeOutcome(outcome.value) === 'written');
const line = computed(() => [
  tooLong.value ? TOO_LONG_LINE : '',
  loginRenewed.value ? 'Nothing was written. Your login is live again: press Write comment to send these words.'
    : outcome.value && !writtenUnderNewWords.value ? commentLine(outcome.value, ownerOrigin) : '',
  typed.value && !canWrite.value ? 'Unlock in another tab; leaving this page drops these words.' : '',
].filter(Boolean).join(' '));
</script>

<template>
  <section aria-label="Comments">
    <h2>Comments<span v-if="total !== undefined" :class="HEADING_COUNT_LOOK">{{ total }}</span></h2>
    <Note v-if="problemLine">{{ problemLine }}</Note>
    <Note v-if="total === 0 && !problem">No comments yet.</Note>
    <button v-if="hasOlder" type="button" :class="OLDER_LOOK" @click="loadOlder">Older</button>
    <article v-for="entry in entries" :key="entry.id" class="mt-3">
      <div :class="ROW_LOOK">
        <span>{{ entry.author.label }}</span>
        <span v-if="entry.author.kind === 'session'">session</span>
        <span v-if="entry.entry_kind !== 'comment'">{{ entry.entry_kind }}</span>
        <span>{{ readTime(entry.at) }}</span>
      </div>
      <p class="mt-1 max-w-[76ch] whitespace-pre-wrap wrap-anywhere">{{ entry.text }}</p>
    </article>
    <template v-if="canWrite || typed">
      <textarea v-model="typed" aria-label="Your comment" :readonly="sending" :class="`${WORDS_BOX_LOOK} read-only:opacity-50`" />
      <button type="button" :class="`mt-2 ${PRIMARY_BUTTON_LOOK}`" :disabled="!canWrite || sending || !text || tooLong" @click="send(draft)">Write comment</button>
      <p class="m-0 mt-2 text-[13px] text-muted">A comment decides nothing: it changes no status, answer or approval.</p>
    </template>
    <p aria-live="polite" class="m-0 mt-2 text-[13px] text-ink">{{ line }}</p>
  </section>
</template>
