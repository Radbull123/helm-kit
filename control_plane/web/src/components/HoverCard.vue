<script setup lang="ts">
// One hover card drawn from a glance: the record's card with only its title and its whole description, or why it has none,
// and Open, the record's page in a new tab, wherever a page may exist.
import { computed, provide } from 'vue';
import { problemSentence } from '../api/problems';
import type { Glance } from '../cards/glanceOf';
import { targetPath } from '../paths';
import Card from './Card.vue';
import { HOVER_CARD_READER } from './hoverCardReader';
import { CARD_LOOK, HOVER_CARD_LOOK, HOVER_CARD_RESET_LOOK, MONO_LOOK } from './looks';
import TextLink from './TextLink.vue';

const props = defineProps<{ glance: Glance }>();
// Ids inside a card are plain links: no card opens from a card.
provide(HOVER_CARD_READER, null);
const OPEN_LABEL = 'Open ↗';
const READING_SENTENCE = 'Reading…';
const page = computed(() => targetPath(props.glance.target));
const sentence = computed(() => {
  switch (props.glance.state) {
    case 'reading':
      return READING_SENTENCE;
    case 'missing':
      return `Not found: the memory holds no ${props.glance.target.id}.`;
    case 'problem':
      return problemSentence(props.glance.problem);
    case 'found':
      return '';
  }
});
</script>

<template>
  <div :class="[HOVER_CARD_LOOK, HOVER_CARD_RESET_LOOK]">
    <Card v-if="glance.state === 'found'" :card="glance.card" scrolling class="min-h-0"><TextLink :to="page" external>{{ OPEN_LABEL }}</TextLink></Card>
    <article v-else :aria-label="glance.target.id" class="min-h-0" :class="CARD_LOOK">
      <span :class="MONO_LOOK">{{ glance.target.id }}</span>
      <p :class="['m-0', glance.state === 'reading' ? 'text-muted' : '']">{{ sentence }}</p>
      <TextLink v-if="glance.state !== 'missing'" :to="page" external>{{ OPEN_LABEL }}</TextLink>
    </article>
  </div>
</template>
