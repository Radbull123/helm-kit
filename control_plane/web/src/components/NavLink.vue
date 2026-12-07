<script setup lang="ts">
// One link of the top bar; the screen being shown is raised and keeps that look under the pointer; a count rides in a badge.
import type { NavItem } from '../frame';
import TextLink from './TextLink.vue';

defineProps<{ item: NavItem; current: boolean }>();
const NAV_LOOK = 'whitespace-nowrap rounded-lg px-2.5 py-1 text-[13.5px] text-muted no-underline hover:bg-hover hover:no-underline';
const CURRENT_NAV_LOOK = 'whitespace-nowrap rounded-lg bg-raised px-2.5 py-1 text-[13.5px] font-semibold text-strong no-underline hover:no-underline';
const COUNT_LOOK = 'ml-1.5 rounded-full bg-accent-solid px-[7px] py-px text-[11px] font-bold text-on-solid';
</script>

<template>
  <TextLink :to="item.to" :look="current ? CURRENT_NAV_LOOK : NAV_LOOK">{{ item.label }}<span v-if="item.count !== undefined" :class="COUNT_LOOK">{{ item.count }}</span></TextLink>
</template>
