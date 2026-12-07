<script setup lang="ts">
// A record text as written: the records the reply names, the acceptance items other tasks hold and the PRs become links,
// the rest stays text; never markup.
import { computed } from 'vue';
import type { NamedIds } from '../api/resources';
import RecordLink from '../components/RecordLink.vue';
import TextLink from '../components/TextLink.vue';
import { partsOf, type PrLinking } from './recordParts';

const props = defineProps<{ text: string; named: NamedIds; linking: PrLinking }>();
const parts = computed(() => partsOf(props.text, props.named, props.linking));
</script>

<template>
  <span>
    <template v-for="(part, position) in parts" :key="position">
      <RecordLink v-if="part.kind === 'record'" :target="part.ref">{{ part.text }}</RecordLink>
      <RecordLink v-else-if="part.kind === 'acceptance'" :target="{ kind: 'acceptance', ...part.ref }">{{ part.text }}</RecordLink>
      <TextLink v-else-if="part.kind === 'pr'" :to="part.href" external>{{ part.text }}</TextLink>
      <template v-else>{{ part.text }}</template>
    </template>
  </span>
</template>
