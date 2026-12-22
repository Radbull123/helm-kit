<script setup lang="ts">
// The frame every screen is drawn in: the top bar, the owner's access line, what went wrong with memory's read, the screen, and the foot, with the chat on the right; and the reader that opens a record link's card.
import { computed, provide } from 'vue';
import { RouterView, useRoute } from 'vue-router';
import { problemSentence } from './api/problems';
import { memoryResource, waitingResource } from './api/resources';
import RecordGlance from './cards/RecordGlance.vue';
import ChatPanel from './chat/ChatPanel.vue';
import Foot from './components/Foot.vue';
import { HOVER_CARD_READER } from './components/hoverCardReader';
import { PAGE_WIDTH_LOOK } from './components/looks';
import Note from './components/Note.vue';
import TopBar from './components/TopBar.vue';
import { useResource } from './composables/useResource';
import { chosenLabel } from './lists/listAddress';
import { footLine, navigationFor, reloadNote } from './frame';
import { FRAME_PROBLEM_SENTENCE } from './frameProblem';
import OwnerAccessFrame from './owner/OwnerAccessFrame.vue';

const route = useRoute();
const { value: memory, problem } = useResource(memoryResource);
// The waiting list's default read, the key the Waiting screen asks first, so on that screen the count costs no request.
const { value: waiting } = useResource(() => waitingResource({}));
const links = computed(() => navigationFor(memory.value, waiting.value?.items.length, chosenLabel(route.query)));
const sentence = computed(() => (problem.value ? problemSentence(problem.value) : undefined));
const note = computed(() => (memory.value ? reloadNote(memory.value) : null));
provide(FRAME_PROBLEM_SENTENCE, sentence);
provide(HOVER_CARD_READER, RecordGlance);
</script>

<template>
  <div class="flex items-start">
    <div class="min-w-0 flex-1">
      <TopBar :links="links" :current="route.meta.nav ?? ''" />
      <OwnerAccessFrame />
      <div v-if="sentence" :class="PAGE_WIDTH_LOOK"><Note>{{ sentence }}</Note></div>
      <RouterView />
      <Foot v-if="memory">{{ footLine(memory) }}</Foot>
      <Foot v-if="note">{{ note }}</Foot>
    </div>
    <ChatPanel />
  </div>
</template>
