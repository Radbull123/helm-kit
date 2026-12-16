<script setup lang="ts">
// The chat on the right of every screen. It is bound to the question, escalation or decision opened last, and shows that record's
// newest conversation as memory's HEAD holds it.
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { chatResource } from '../api/chat';
import { useOwnerSession } from '../composables/useOwnerSession';
import { useResource } from '../composables/useResource';
import { QUIET_BUTTON_LOOK } from '../owner/ownerLooks';
import { RECORD_COLLECTIONS } from '../paths';
import { RECORD_ROUTE } from '../routeNames';

const CHAT_COLLECTIONS: ReadonlySet<string> = new Set([RECORD_COLLECTIONS.question, RECORD_COLLECTIONS.escalation, RECORD_COLLECTIONS.decision]);
const OPEN_KEY = 'helm-chat-open';
const OPEN = 'open';
const CLOSED = 'closed';
const OPEN_LOOK = 'sticky top-0 flex h-screen w-[380px] shrink-0 flex-col gap-2 overflow-y-auto border-l border-line bg-card p-3 text-[13px] text-ink';
const CLOSED_LOOK = 'sticky top-0 shrink-0 border-l border-line p-1';
const TEXT_LOOK = 'whitespace-pre-wrap break-words';

const route = useRoute();
const { session, onOwnerHost } = useOwnerSession();
const open = ref(localStorage.getItem(OPEN_KEY) === OPEN);
watch(open, (isOpen) => localStorage.setItem(OPEN_KEY, isOpen ? OPEN : CLOSED));
const bound = ref<string>();

// A list screen keeps the record opened last, so the owner can look something up and go on talking about it.
watch(() => route.params, (params) => {
  if (route.name === RECORD_ROUTE && CHAT_COLLECTIONS.has(String(params.collection))) bound.value = String(params.id);
}, { immediate: true });

const unlocked = computed(() => onOwnerHost && session.value?.state === 'unlocked');
const { value: chat } = useResource(() => chatResource(bound.value ?? ''), () => open.value && unlocked.value && bound.value !== undefined);
const conversationText = computed(() => (chat.value?.chat === 'on' ? chat.value.conversation?.text ?? '' : ''));
</script>

<template>
  <aside aria-label="Chat" :class="open ? OPEN_LOOK : CLOSED_LOOK">
    <button type="button" :class="QUIET_BUTTON_LOOK" :aria-expanded="open" @click="open = !open">{{ open ? 'Close chat' : 'Chat' }}</button>
    <template v-if="open">
      <p v-if="bound" class="font-mono text-[12px] text-muted">{{ bound }}</p>
      <div v-if="conversationText" :class="TEXT_LOOK">{{ conversationText }}</div>
    </template>
  </aside>
</template>
