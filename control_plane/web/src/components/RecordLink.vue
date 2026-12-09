<script setup lang="ts">
// A link to a record that can preview it: with a reader provided, pointing at it or focusing it by keyboard opens the
// reader's card right after it, kept while the pointer or focus is on either; with none, it is a plain link.
import { computed, inject, ref, type ComponentPublicInstance } from 'vue';
import { useHoverCard } from '../composables/useHoverCard';
import { targetPath, type CardTarget } from '../paths';
import { HOVER_CARD_READER } from './hoverCardReader';
import TextLink from './TextLink.vue';

defineOptions({ inheritAttrs: false });
const props = defineProps<{ target: CardTarget; mono?: boolean }>();
const reader = inject(HOVER_CARD_READER, null);
const link = ref<ComponentPublicInstance | null>(null);
const glance = ref<ComponentPublicInstance | null>(null);
const anchor = computed(() => elementOf(link.value));
// One reader per target, so a link handed another target never shows the previous record while the next one is read.
const readerKey = computed(() => `${targetPath(props.target)} ${props.target.id}`);
const hover = useHoverCard(returnFocus);
const open = hover.open;

function elementOf(part: ComponentPublicInstance | null): HTMLElement | null {
  return part?.$el instanceof HTMLElement ? part.$el : null;
}
function returnFocus(): void {
  if (elementOf(glance.value)?.contains(document.activeElement)) anchor.value?.focus();
}
// Focus moving between the link and its own card is still on this card.
function focusLeft(event: FocusEvent): void {
  const next = event.relatedTarget;
  const staysHere = next instanceof Node && [anchor.value, elementOf(glance.value)].some((part) => part?.contains(next) === true);
  if (!staysHere) hover.focusLeave();
}
const linkListeners = reader === null ? {} : {
  pointerenter: (event: PointerEvent) => hover.linkEnter(event.pointerType),
  pointerleave: hover.linkLeave,
  pointerdown: hover.pointerPress,
  focusin: hover.focusEnter,
  focusout: focusLeft,
};
</script>

<template>
  <TextLink ref="link" v-bind="$attrs" :to="targetPath(target)" :mono="mono" v-on="linkListeners"><slot /></TextLink>
  <component :is="reader" v-if="reader !== null && open" ref="glance" :key="readerKey" :target="target" :anchor="anchor"
    @pointerenter="hover.cardEnter" @pointerleave="hover.cardLeave" @pointerdown="hover.pointerPress" @focusin="hover.focusEnter" @focusout="focusLeft" />
</template>
