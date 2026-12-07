<script setup lang="ts">
// One hover card drawn from a glance: the record's card with only its title and a cut description, or that it is being read.
import type { Glance } from '../cards/glanceOf';
import Card from './Card.vue';
import { CARD_LOOK, HOVER_CARD_LOOK, MONO_LOOK } from './looks';

defineProps<{ glance: Glance }>();
const READING_SENTENCE = 'Reading…';
</script>

<template>
  <div :class="HOVER_CARD_LOOK">
    <Card v-if="glance.state === 'found'" :card="glance.card" />
    <article v-else :aria-label="glance.target.id" :class="CARD_LOOK">
      <span :class="MONO_LOOK">{{ glance.target.id }}</span>
      <p class="m-0 text-muted">{{ READING_SENTENCE }}</p>
    </article>
  </div>
</template>
