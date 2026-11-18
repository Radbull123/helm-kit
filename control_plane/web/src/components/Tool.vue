<script setup lang="ts">
// A round button for a choice that keeps you on the page, a filter or a sort; the chosen one is violet and keeps its look
// under the pointer (stylesheet.py:37-40).
import TextLink from './TextLink.vue';

defineProps<{ to: string; active: boolean; count?: number }>();
const TOOL_BASE = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-[13px] no-underline hover:no-underline';
const TOOL_OFF = `${TOOL_BASE} border-line text-ink hover:border-faint`;
const TOOL_ON = `${TOOL_BASE} border-accent-bg bg-accent-bg font-semibold text-accent`;
const COUNT_OFF = 'font-normal text-muted';
const COUNT_ON = 'font-normal opacity-75';
</script>

<template>
  <TextLink :to="to" :look="active ? TOOL_ON : TOOL_OFF"><slot /><span v-if="count !== undefined" :class="active ? COUNT_ON : COUNT_OFF">{{ count }}</span></TextLink>
</template>
