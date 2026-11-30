<script setup lang="ts">
// A record text as written: the records the reply names and the PRs become links, the rest stays text; never markup.
import { computed } from 'vue';
import type { RecordRef } from '../api/resources';
import TextLink from '../components/TextLink.vue';
import { recordPath } from '../paths';
import { partsOf, type PrLinking } from './recordParts';

const props = defineProps<{ text: string; mentions: readonly RecordRef[]; linking: PrLinking }>();
const parts = computed(() => partsOf(props.text, props.mentions, props.linking));
</script>

<template>
  <span>
    <template v-for="(part, position) in parts" :key="position">
      <TextLink v-if="part.kind === 'record'" :to="recordPath(part.ref)">{{ part.text }}</TextLink>
      <TextLink v-else-if="part.kind === 'pr'" :to="part.href" external>{{ part.text }}</TextLink>
      <template v-else>{{ part.text }}</template>
    </template>
  </span>
</template>
