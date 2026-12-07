<script setup lang="ts">
// One link look and one routing rule: the router takes a path only when one of its screens draws it; any other is a full page load.
import { computed } from 'vue';
import { RouterLink, useRouter } from 'vue-router';
import { NOT_FOUND_ROUTE } from '../routeNames';
import { FOCUS_LOOK, MONO_LOOK, SQUARE_FOCUS_LOOK } from './looks';

const props = defineProps<{ to: string; external?: boolean; look?: string; mono?: boolean }>();
const DEFAULT_LINK_LOOK = `text-link no-underline hover:underline ${SQUARE_FOCUS_LOOK}`;  // the look of every plain link
const router = useRouter();
const drawnHere = computed(() => !props.external && router.resolve(props.to).name !== NOT_FOUND_ROUTE);
const classes = computed(() => [props.look ?? DEFAULT_LINK_LOOK, FOCUS_LOOK, props.mono ? MONO_LOOK : '']);
</script>

<template>
  <RouterLink v-if="drawnHere" :to="to" :class="classes"><slot /></RouterLink>
  <a v-else-if="external" :href="to" target="_blank" rel="noopener" :class="classes"><slot /></a>
  <a v-else :href="to" :class="classes"><slot /></a>
</template>
