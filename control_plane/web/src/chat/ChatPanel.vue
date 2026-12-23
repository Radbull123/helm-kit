<script setup lang="ts">
// The chat on the right of every screen. It is bound to the question, escalation or decision opened last, and shows that record's
// newest conversation as memory's HEAD holds it.
import { computed, inject, ref, useTemplateRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useQueryClient } from '@tanstack/vue-query';
import { chatKey, chatResource, sendTurn, type ChatMessage, type ChatReadReply } from '../api/chat';
import type { ApiProblem } from '../api/client';
import { WORDS_MAX_LENGTH } from '../api/owner';
import { MONO_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useResource } from '../composables/useResource';
import { FRAME_PROBLEM_SENTENCE, unlessFrameSays } from '../frameProblem';
import { PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK, WORDS_BOX_LOOK } from '../owner/ownerLooks';
import { failedWriteSentence, leavesOutcomeUnknown, readOnlyLine, refusalSentence } from '../owner/ownerSentences';
import { RECORD_COLLECTIONS } from '../paths';
import { RECORD_ROUTE } from '../routeNames';

const CHAT_COLLECTIONS: ReadonlySet<string> = new Set([RECORD_COLLECTIONS.question, RECORD_COLLECTIONS.escalation, RECORD_COLLECTIONS.decision]);
const OPEN_KEY = 'helm-chat-open';
const OPEN = 'open';
const CLOSED = 'closed';
const OPEN_LOOK = 'sticky top-0 flex h-screen w-[380px] shrink-0 flex-col gap-2 overflow-y-auto border-l border-line bg-card p-3 text-[13px] text-ink';
const CLOSED_LOOK = 'sticky top-0 shrink-0 border-l border-line p-1';
// The head stays while the messages scroll under it; the negative top covers the panel's own padding.
const HEAD_LOOK = 'flex flex-col gap-2';
const OPEN_HEAD_LOOK = `${HEAD_LOOK} sticky -top-3 z-10 -mt-3 bg-card pt-3`;
const TEXT_LOOK = 'whitespace-pre-wrap break-words';
const AUTHOR_LABELS = { owner: 'You', session: 'The session' } as const satisfies Record<ChatMessage['author'], string>;
const AUTHOR_LOOK = 'text-[12px] font-semibold text-muted';
const BOUND_ID_LOOK = `${MONO_LOOK} text-muted`;
const PENDING_LINE = 'The session is answering…';
// The worker takes one turn at a time for the whole pane, so another record's turn also holds this record's box.
const stillAnsweringLine = (id: string): string => `The session is still answering on ${id}; send here when its answer is in.`;
const NOT_KEPT_LABEL = 'Not kept';
const UNBOUND_LINE = 'Open a question, escalation or decision to talk about it.';
const LOCKED_LINE = 'Unlock as the owner to talk about a record: run harness web unlock.';
const NEW_CONVERSATION_LOOK = `${QUIET_BUTTON_LOOK} aria-pressed:bg-hover aria-pressed:text-ink`;
const WORKER_MISSING_LINE = 'The chat worker is not running; stop the Control Plane and start it again with harness web.';

const route = useRoute();
const { access, session, onOwnerHost, ownerOrigin, noteRefusal } = useOwnerSession();
const queryClient = useQueryClient();
const words = ref('');
const startNew = ref(false);
const inFlight = ref<{ readonly id: string; readonly words: string }>();  // the turn being answered: its record and the owner's words
const sending = computed(() => inFlight.value !== undefined);
const refusal = ref<string>();
const unkept = ref<string>();
// A browser that blocks storage still gets a working panel: closed, and open only until the page is reloaded.
function wasLeftOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) === OPEN;
  } catch {
    return false;
  }
}
function rememberOpen(isOpen: boolean): void {
  try {
    localStorage.setItem(OPEN_KEY, isOpen ? OPEN : CLOSED);
  } catch {
    // nothing to keep the choice in
  }
}
const open = ref(wasLeftOpen());
watch(open, rememberOpen);
const bound = ref<string>();
const wordsInFlight = computed(() => (inFlight.value?.id === bound.value ? inFlight.value?.words : undefined));
// What the owner pressed, what was refused and the words written all belong to one record, so none of it carries to the next.
watch(bound, () => {
  startNew.value = false;
  refusal.value = undefined;
  unkept.value = undefined;
  words.value = '';
});

// A list screen keeps the record opened last, so the owner can look something up and go on talking about it.
watch(() => route.params, (params) => {
  if (route.name === RECORD_ROUTE && CHAT_COLLECTIONS.has(String(params.collection))) bound.value = String(params.id);
}, { immediate: true });

const unlocked = computed(() => onOwnerHost && session.value?.state === 'unlocked');
const { value: chat, problem } = useResource(() => chatResource(bound.value), () => open.value && unlocked.value);
// A read refused for an ended login makes every part read the login again, as a refused post does.
watch(problem, (failed) => {
  if (failed !== undefined) noteRefusal(failed);
});
const frameSentence = inject(FRAME_PROBLEM_SENTENCE, undefined);
// A refused read says why in the owner's words; a server that is down, in the app's, unless the frame already says it.
function readFailureSentence(failed: ApiProblem): string | undefined {
  return failed.kind === 'refused' ? refusalSentence(failed, ownerOrigin) : unlessFrameSays(failed, frameSentence?.value);
}
// What memory holds, then the words just sent, until the conversation that holds them too is back.
const said = computed<readonly ChatMessage[]>(() => {
  const kept = chat.value?.chat === 'on' ? chat.value.conversation?.messages ?? [] : [];
  return wordsInFlight.value === undefined ? kept : [...kept, { author: 'owner', text: wordsInFlight.value }];
});

// The first reason the chat cannot be used, in the order the owner fixes them; none means the composer is drawn.
const blocker = computed<string | undefined>(() => {
  if (!onOwnerHost) return `Talking to the session works only on ${ownerOrigin}. Open the page there.`;
  // Unlock takes the owner key, so with writes off it cannot help: the line names the .env file that holds the key instead.
  if (!unlocked.value) return access.value?.writes === 'off' ? readOnlyLine(access.value.env_file) : LOCKED_LINE;
  if (problem.value) return readFailureSentence(problem.value);
  if (chat.value?.chat === 'off') return `The chat is off: add the line ${chat.value.turn_on} to ${chat.value.settings_file} and start harness web again.`;
  if (bound.value === undefined) return UNBOUND_LINE;
  if (chat.value?.chat === 'on' && chat.value.worker === 'missing') return WORKER_MISSING_LINE;
  return undefined;
});

// The newest message is brought into view when it is drawn: by a turn, by opening the panel, or once a blocker line is gone.
const messageElements = useTemplateRef<HTMLElement[]>('messageElements');
watch([said, open, blocker], () => messageElements.value?.at(-1)?.scrollIntoView({ block: 'nearest' }), { flush: 'post' });

// Once a turn has ended, what the panel shows is the conversation the API read back from memory's HEAD, not the words it sent.
async function send(): Promise<void> {
  const id = bound.value;
  const csrf = session.value?.csrf;
  const text = words.value;
  if (sending.value || id === undefined || !csrf || !text.trim()) return;
  const startsConversation = startNew.value || !(chat.value?.chat === 'on' && chat.value.conversation);
  inFlight.value = { id, words: text };
  refusal.value = undefined;
  unkept.value = undefined;
  words.value = '';
  const result = await sendTurn(id, { csrf, text, new: startsConversation });
  inFlight.value = undefined;
  if (result.ok) {
    startNew.value = false;
    queryClient.setQueryData<ChatReadReply>(chatKey(id), (shown) => (shown?.chat === 'on' ? { ...shown, conversation: result.value.conversation } : shown));
    return;
  }
  const outcomeUnknown = leavesOutcomeUnknown(result.problem);
  if (outcomeUnknown) void queryClient.invalidateQueries({ queryKey: chatKey(id) });  // show whether the turn landed
  noteRefusal(result.problem);
  if (bound.value !== id) return;  // the owner moved to another record, whose panel this refusal is not about
  if (!outcomeUnknown) words.value = text;  // words go back unless the turn may be in memory: a second Send would write it again
  refusal.value = failedWriteSentence(result.problem, ownerOrigin);
  unkept.value = result.problem.kind === 'refused' ? result.problem.reply : undefined;  // the API sends a reply only with `not written`
}
</script>

<template>
  <aside aria-label="Chat" :class="open ? OPEN_LOOK : CLOSED_LOOK">
    <header :class="open ? OPEN_HEAD_LOOK : HEAD_LOOK">
      <button type="button" :class="QUIET_BUTTON_LOOK" :aria-expanded="open" @click="open = !open">{{ open ? 'Close chat' : 'Chat' }}</button>
      <p v-if="open && bound" :class="BOUND_ID_LOOK">{{ bound }}</p>
    </header>
    <template v-if="open">
      <Note v-if="blocker">{{ blocker }}</Note>
      <template v-else-if="chat && !problem">
        <article v-for="(message, position) in said" ref="messageElements" :key="position" class="scroll-mt-20 scroll-mb-38">
          <p :class="AUTHOR_LOOK">{{ AUTHOR_LABELS[message.author] }}</p>
          <p :class="TEXT_LOOK">{{ message.text }}</p>
        </article>
        <p v-if="wordsInFlight !== undefined" class="text-muted">{{ PENDING_LINE }}</p>
        <p v-else-if="inFlight" class="text-muted">{{ stillAnsweringLine(inFlight.id) }}</p>
        <div v-if="unkept" :class="TEXT_LOOK"><strong>{{ NOT_KEPT_LABEL }}</strong>: {{ unkept }}</div>
        <p v-if="refusal" role="alert">{{ refusal }}</p>
        <textarea v-model="words" aria-label="Your words" :maxlength="WORDS_MAX_LENGTH" :disabled="sending" :class="WORDS_BOX_LOOK" />
        <div class="flex gap-2">
          <button type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="send">Send</button>
          <button type="button" :class="NEW_CONVERSATION_LOOK" :aria-pressed="startNew" :disabled="sending" @click="startNew = !startNew">New conversation</button>
        </div>
      </template>
    </template>
  </aside>
</template>
