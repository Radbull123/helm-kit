<script setup lang="ts">
// The chat on the right of every screen. It is bound to the question, escalation or decision opened last, and shows that record's
// newest conversation as memory's HEAD holds it; from Start to Finish it stays on the open chat's record.
import { computed, inject, ref, useTemplateRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useQueryClient } from '@tanstack/vue-query';
import { CHAT_KEY, chatKey, chatResource, pressChat, sendTurn, type ChatButton, type ChatMessage, type ChatReadReply } from '../api/chat';
import type { ApiProblem } from '../api/client';
import { WORDS_MAX_LENGTH } from '../api/owner';
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, MONO_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import TextLink from '../components/TextLink.vue';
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
const OPEN_LOOK = 'sticky top-0 flex h-screen w-[min(380px,100vw)] shrink-0 flex-col gap-2 overflow-y-auto border-l border-line bg-card p-3 text-[13px] text-ink';
const CLOSED_LOOK = 'sticky top-0 shrink-0 border-l border-line p-1';
// The head stays while the messages scroll under it; the negative top covers the panel's own padding.
const HEAD_LOOK = 'flex flex-col gap-2';
const OPEN_HEAD_LOOK = `${HEAD_LOOK} sticky -top-3 z-10 -mt-3 bg-card pt-3`;
const TEXT_LOOK = 'whitespace-pre-wrap break-words';
const AUTHOR_LABELS = { owner: 'You', session: 'The session' } as const satisfies Record<ChatMessage['author'], string>;
const AUTHOR_LOOK = 'text-[12px] font-semibold text-muted';
const BOUND_ID_LOOK = `${MONO_LOOK} text-muted`;
const FINISH_BUTTON_LOOK = `${BTN_BASE} ${BTN_LOOKS.plain} ${FOCUS_LOOK}`;
const PENDING_LINE = 'The session is answering…';
const NOT_KEPT_LABEL = 'Not kept';
const UNBOUND_LINE = 'Open a question, escalation or decision to talk about it.';
const LOCKED_LINE = 'Unlock as the owner to talk about a record: run harness web unlock.';
const START_LINE = 'Start opens a new conversation about this record, on your own Claude login. Start itself uses nothing of your plan; each message you send does. After Finish no message is sent.';
const TERMS_ADDRESS = 'https://github.com/Radbull123/helm-kit/blob/main/control_plane/README.md#before-your-first-start';
const FINISHING_LINE = 'Finishing…';
const OPEN_LINE = 'The chat is open. Ask your first question.';
const WORKER_MISSING_LINE = 'The chat worker is not running; stop the Control Plane and start it again with harness web.';

const route = useRoute();
const { access, session, onOwnerHost, ownerOrigin, noteRefusal } = useOwnerSession();
const queryClient = useQueryClient();
const words = ref('');
const pressed = ref<ChatButton>();  // Start or Finish, until the API answers it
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
const lastOpened = ref<string>();
// A list screen keeps the record opened last, so the owner can look something up and go on talking about it.
watch(() => route.params, (params) => {
  if (route.name === RECORD_ROUTE && CHAT_COLLECTIONS.has(String(params.collection))) lastOpened.value = String(params.id);
}, { immediate: true });

const unlocked = computed(() => onOwnerHost && session.value?.state === 'unlocked');
// While a chat is open every read answers with it, so the panel stays on its record, whatever record the owner opens.
const chatOpen = ref(false);
const { value: chat, problem } = useResource(() => chatResource(lastOpened.value, chatOpen.value), () => open.value && unlocked.value);
watch(chat, (reply) => {
  if (reply !== undefined) chatOpen.value = reply.open;
}, { immediate: true });
const bound = computed(() => (chat.value?.open ? chat.value.record_id : undefined) ?? lastOpened.value);
const wordsInFlight = computed(() => (inFlight.value?.id === bound.value ? inFlight.value?.words : undefined));
// What was refused and the words written belong to one record, so neither carries to the next.
watch(bound, () => {
  refusal.value = undefined;
  unkept.value = undefined;
  words.value = '';
});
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
  const kept = chat.value?.conversation?.messages ?? [];
  return wordsInFlight.value === undefined ? kept : [...kept, { author: 'owner', text: wordsInFlight.value }];
});

// The first reason the chat cannot be used, in the order the owner fixes them; none means the composer is drawn.
const blocker = computed<string | undefined>(() => {
  if (!onOwnerHost) return `Talking to the session works only on ${ownerOrigin}. Open the page there.`;
  // Unlock takes the owner key, so with writes off it cannot help: the line names the .env file that holds the key instead.
  if (!unlocked.value) return access.value?.writes === 'off' ? readOnlyLine(access.value.env_file) : LOCKED_LINE;
  if (problem.value) return readFailureSentence(problem.value);
  if (bound.value === undefined) return UNBOUND_LINE;
  if (chat.value?.worker === 'missing') return WORKER_MISSING_LINE;
  return undefined;
});

// The newest message is brought into view when it is drawn: by a turn, by opening the panel, or once a blocker line is gone.
const messageElements = useTemplateRef<HTMLElement[]>('messageElements');
watch([said, open, blocker], () => messageElements.value?.at(-1)?.scrollIntoView({ block: 'nearest' }), { flush: 'post' });

// The reply shows the chat as it now stands. After a refusal it is read again: another tab may have started or finished it.
async function press(button: ChatButton): Promise<void> {
  const id = bound.value;
  const csrf = session.value?.csrf;
  if (pressed.value !== undefined || id === undefined || !csrf) return;
  pressed.value = button;
  refusal.value = undefined;
  const result = await pressChat(id, button, csrf);
  pressed.value = undefined;
  if (result.ok) {
    const shownKey = chatKey(lastOpened.value);
    queryClient.removeQueries({ queryKey: CHAT_KEY, type: 'inactive' });  // what other records' panels last read is no longer so
    const elsewhere = result.value.record_id !== lastOpened.value;
    // A chat finished on another record leaves the panel to the record on the screen, whose own conversation the next read brings.
    queryClient.setQueryData<ChatReadReply>(shownKey, elsewhere && !result.value.open ? { ...result.value, conversation: null } : result.value);
    if (elsewhere) void queryClient.invalidateQueries({ queryKey: shownKey });
    return;
  }
  refuse(id, result.problem);
}

function refuse(id: string, failed: ApiProblem): void {
  void queryClient.invalidateQueries({ queryKey: CHAT_KEY });
  noteRefusal(failed);
  if (bound.value === id) refusal.value = failedWriteSentence(failed, ownerOrigin);
}

// Once a turn has ended, what the panel shows is the conversation the API read back from memory's HEAD, not the words it sent.
async function send(): Promise<void> {
  const id = bound.value;
  const csrf = session.value?.csrf;
  const text = words.value;
  if (sending.value || id === undefined || !csrf || !text.trim()) return;
  inFlight.value = { id, words: text };
  refusal.value = undefined;
  unkept.value = undefined;
  words.value = '';
  const result = await sendTurn(id, { csrf, text });
  inFlight.value = undefined;
  if (result.ok) {
    queryClient.setQueryData<ChatReadReply>(chatKey(lastOpened.value), (shown) => (shown?.record_id === id ? { ...shown, conversation: result.value.conversation } : shown));
    return;
  }
  refuse(id, result.problem);
  if (bound.value !== id) return;  // the owner moved to another record, whose panel this refusal is not about
  if (!leavesOutcomeUnknown(result.problem)) words.value = text;  // words go back unless the turn may be in memory: a second Send would write it again
  unkept.value = result.problem.kind === 'refused' ? result.problem.reply : undefined;  // the API sends a reply only with `not written`
}
</script>

<template>
  <aside aria-label="Chat" :class="open ? OPEN_LOOK : CLOSED_LOOK">
    <header :class="open ? OPEN_HEAD_LOOK : HEAD_LOOK">
      <div class="flex justify-between gap-2">
        <button type="button" :class="QUIET_BUTTON_LOOK" :aria-expanded="open" @click="open = !open">{{ open ? 'Hide chat' : 'Chat' }}</button>
        <button v-if="open && !blocker && chat?.open" type="button" :class="FINISH_BUTTON_LOOK" :disabled="pressed !== undefined" @click="press('finish')">Finish</button>
      </div>
      <p v-if="open && bound" :class="BOUND_ID_LOOK">{{ !blocker && chat?.open ? `Open chat: ${bound}` : bound }}</p>
    </header>
    <template v-if="open">
      <Note v-if="blocker">{{ blocker }}</Note>
      <template v-else-if="chat && !problem">
        <article v-for="(message, position) in said" ref="messageElements" :key="position" class="scroll-mt-20 scroll-mb-48">
          <p :class="AUTHOR_LOOK">{{ AUTHOR_LABELS[message.author] }}</p>
          <p :class="TEXT_LOOK">{{ message.text }}</p>
        </article>
        <p v-if="pressed === 'finish'" class="text-muted">{{ FINISHING_LINE }}</p>
        <p v-else-if="wordsInFlight !== undefined" class="text-muted">{{ PENDING_LINE }}</p>
        <div v-if="unkept" :class="TEXT_LOOK"><strong>{{ NOT_KEPT_LABEL }}</strong>: {{ unkept }}</div>
        <p v-if="refusal" role="alert">{{ refusal }}</p>
        <template v-if="chat.open">
          <p v-if="said.length === 0" class="text-muted">{{ OPEN_LINE }}</p>
          <textarea v-model="words" aria-label="Your words" :maxlength="WORDS_MAX_LENGTH" :disabled="sending" :class="WORDS_BOX_LOOK" />
          <button type="button" :class="[PRIMARY_BUTTON_LOOK, 'self-start']" :disabled="sending" @click="send">Send</button>
        </template>
        <template v-else>
          <p class="text-muted">{{ START_LINE }}</p>
          <p class="text-muted">Before your first Start, read <TextLink :to="TERMS_ADDRESS" external>Anthropic's terms for this use</TextLink>.</p>
          <button type="button" :class="[PRIMARY_BUTTON_LOOK, 'self-start']" :disabled="pressed !== undefined" @click="press('start')">Start</button>
        </template>
      </template>
    </template>
  </aside>
</template>
