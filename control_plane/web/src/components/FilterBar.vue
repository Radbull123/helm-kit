<script setup lang="ts">
// Rows of chips above a list, one row per filter; a row may end in something of the screen's own, in the slot named for it.
import type { FilterGroup } from './filters';
import Tool from './Tool.vue';
import Toolbar from './Toolbar.vue';
import Tools from './Tools.vue';

defineProps<{ groups: readonly FilterGroup[] }>();
</script>

<template>
  <Toolbar>
    <Tools v-for="group in groups" :key="group.name" :name="group.name">
      <Tool v-for="chip in group.chips" :key="chip.text" :to="chip.to" :active="chip.active" :count="chip.count">{{ chip.text }}</Tool>
      <slot :name="group.name" />
    </Tools>
    <slot />
  </Toolbar>
</template>
