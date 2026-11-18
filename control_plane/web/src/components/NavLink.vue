<script setup lang="ts">
// One link of the top bar; the screen being shown is raised and keeps that look under the pointer (stylesheet.py:24-25).
import type { NavItem } from '../frame';
import CountBadge from './CountBadge.vue';
import TextLink from './TextLink.vue';

defineProps<{ item: NavItem; current: boolean }>();
const NAV_LOOK = 'whitespace-nowrap rounded-lg px-2.5 py-1 text-[13.5px] text-muted no-underline hover:bg-hover hover:no-underline';
const CURRENT_NAV_LOOK = 'whitespace-nowrap rounded-lg bg-raised px-2.5 py-1 text-[13.5px] font-semibold text-strong no-underline hover:no-underline';
</script>

<template>
  <TextLink :to="item.to" :look="current ? CURRENT_NAV_LOOK : NAV_LOOK">{{ item.label }}<CountBadge v-if="item.count !== undefined" :count="item.count" /></TextLink>
</template>
