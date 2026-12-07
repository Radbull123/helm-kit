<script setup lang="ts">
// A link to a record that can preview it: with a reader provided, pointing at it or focusing it by keyboard opens the
// reader's card right after it; with none, it is a plain link.
import { computed, inject, ref, type ComponentPublicInstance } from 'vue';
import { useHoverCard } from '../composables/useHoverCard';
import { targetPath, type CardTarget } from '../paths';
import { HOVER_CARD_READER } from './hoverCardReader';
import TextLink from './TextLink.vue';

defineOptions({ inheritAttrs: false });
const props = defineProps<{ target: CardTarget; mono?: boolean }>();
const reader = inject(HOVER_CARD_READER, null);
const link = ref<ComponentPublicInstance | null>(null);
const anchor = computed(() => (link.value?.$el instanceof HTMLElement ? link.value.$el : null));
// One reader per target, so a link handed another target never shows the previous record while the next one is read.
const readerKey = computed(() => `${targetPath(props.target)} ${props.target.id}`);
const hover = useHoverCard();
const open = hover.open;
const linkListeners = reader === null ? {} : {
  pointerenter: (event: PointerEvent) => hover.linkEnter(event.pointerType),
  pointerleave: hover.linkLeave,
  pointerdown: hover.pointerPress,
  focusin: hover.focusEnter,
  focusout: hover.focusLeave,
};
</script>

<template>
  <TextLink ref="link" v-bind="$attrs" :to="targetPath(target)" :mono="mono" v-on="linkListeners"><slot /></TextLink>
  <component :is="reader" :key="readerKey" v-if="reader !== null && open" :target="target" :anchor="anchor" />
</template>
