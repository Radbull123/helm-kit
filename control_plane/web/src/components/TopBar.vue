<script setup lang="ts">
// The bar on every page: the brand, one link per screen, and the id-or-words search the server answers (stylesheet.py:22-28, 128).
import { BRAND, SEARCH_PLACEHOLDER, type NavItem } from '../frame';
import { HOME_PATH, SEARCH_PATH } from '../paths';
import { FIELD_LOOK, FOCUS_LOOK, SQUARE_FOCUS_LOOK } from './looks';
import NavLink from './NavLink.vue';
import TextLink from './TextLink.vue';

defineProps<{ links: readonly NavItem[]; current: string }>();
const BRAND_LOOK = `text-[15px] text-strong no-underline hover:underline ${SQUARE_FOCUS_LOOK}`;
</script>

<template>
  <header class="sticky top-0 z-[5] flex h-[46px] items-center gap-5 border-b border-line bg-bg px-[18px]">
    <b class="whitespace-nowrap"><TextLink :to="HOME_PATH" :look="BRAND_LOOK">{{ BRAND }}</TextLink></b>
    <nav class="flex min-w-0 gap-1 overflow-x-auto">
      <NavLink v-for="item in links" :key="item.key" :item="item" :current="item.key === current" />
    </nav>
    <form :action="SEARCH_PATH" class="ml-auto">
      <input name="q" :placeholder="SEARCH_PLACEHOLDER" :aria-label="SEARCH_PLACEHOLDER" :class="[FIELD_LOOK, FOCUS_LOOK, 'max-wide:hidden']" />
    </form>
  </header>
</template>
