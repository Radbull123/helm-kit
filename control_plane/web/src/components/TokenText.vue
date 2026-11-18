<script setup lang="ts">
// Record text: an id links to its record, a PR links only when the PR base is set, and the rest stays text (pages.py PageDrawer.linked).
import { isIdToken, isPrToken, type Token } from '../api/tokens';
import { recordPath } from '../paths';
import TextLink from './TextLink.vue';

defineProps<{ tokens: readonly Token[]; prUrlBase: string | null }>();
</script>

<template>
  <span>
    <template v-for="(token, position) in tokens" :key="position">
      <TextLink v-if="isIdToken(token)" :to="recordPath(token.id)">{{ token.id }}</TextLink>
      <TextLink v-else-if="isPrToken(token) && prUrlBase !== null" :to="`${prUrlBase}${token.pr}`" external>#{{ token.pr }}</TextLink>
      <template v-else-if="isPrToken(token)">#{{ token.pr }}</template>
      <template v-else>{{ token.text }}</template>
    </template>
  </span>
</template>
