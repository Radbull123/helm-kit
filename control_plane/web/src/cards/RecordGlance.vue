<script setup lang="ts">
// Reads the record a hover card is for and places the card beside its link; HoverCard only draws what it is given.
import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/vue';
import { computed, ref, toRef } from 'vue';
import { recordResource } from '../api/resources';
import HoverCard from '../components/HoverCard.vue';
import { useResource } from '../composables/useResource';
import { RECORD_COLLECTIONS, recordOf, type CardTarget } from '../paths';
import { glanceOf } from './glanceOf';

const props = defineProps<{ target: CardTarget; anchor: HTMLElement | null }>();
const LINK_GAP_PX = 6;  // the gap the close grace lets the pointer cross
const VIEWPORT_MARGIN_PX = 8;
const floating = ref<HTMLElement | null>(null);
const { floatingStyles } = useFloating(toRef(props, 'anchor'), floating, {
  strategy: 'fixed',
  placement: 'bottom-start',
  middleware: [offset(LINK_GAP_PX), flip(), shift({ padding: VIEWPORT_MARGIN_PX })],
  whileElementsMounted: autoUpdate,
});
const { value: reply, problem } = useResource(() => {
  const record = recordOf(props.target);
  return recordResource(RECORD_COLLECTIONS[record.kind], record.id);
});
const glance = computed(() => glanceOf(props.target, reply.value, problem.value));
</script>

<template>
  <div ref="floating" data-hover-card class="z-50" :style="floatingStyles"><HoverCard :glance="glance" /></div>
</template>
