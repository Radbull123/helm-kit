<script setup lang="ts">
// One chip of a toolbar row: a link to the list with that choice made, raised when it is the choice shown (`.tool`).
import { TOOL_COUNT_LOOK, TOOL_LOOK, TOOL_ON_COUNT_LOOK, TOOL_ON_LOOK } from './looks';
import TextLink from './TextLink.vue';

defineProps<{ text: string; to: string; active: boolean; count: number | undefined }>();
</script>

<template>
  <TextLink :to="to" :look="active ? TOOL_ON_LOOK : TOOL_LOOK">{{ text }}<span v-if="count !== undefined" :class="active ? TOOL_ON_COUNT_LOOK : TOOL_COUNT_LOOK">{{ count }}</span></TextLink>
</template>
