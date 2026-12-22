<script setup lang="ts">
// A record's status as a button that opens the statuses it may move to; it knows no route, so a card, a page or a side panel can hold it.
import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/vue';
import { nextTick, ref } from 'vue';
import { FEATURE_STATUSES, type FeatureStatus } from '../api/owner';
import { FOCUS_LOOK } from '../components/looks';
import Pill from '../components/Pill.vue';
import { QUIET_BUTTON_LOOK } from './ownerLooks';
import { statusWords } from './ownerSentences';

const props = defineProps<{ recordId: string; status: string; disabled?: boolean }>();
const emit = defineEmits<{ choose: [to: FeatureStatus] }>();
const TRIGGER_GAP_PX = 4;
const VIEWPORT_MARGIN_PX = 8;
const TRIGGER_LOOK = `inline-flex items-center gap-1 rounded-md ${FOCUS_LOOK} aria-disabled:opacity-50`;
const PANEL_LOOK = 'z-50 flex w-48 flex-col gap-1 rounded-xl border border-line bg-card p-2 shadow-lg';
const open = ref(false);
const trigger = ref<HTMLButtonElement | null>(null);
const panel = ref<HTMLElement | null>(null);
const { floatingStyles } = useFloating(trigger, panel, { strategy: 'fixed', placement: 'bottom-start',
  middleware: [offset(TRIGGER_GAP_PX), flip(), shift({ padding: VIEWPORT_MARGIN_PX })], whileElementsMounted: autoUpdate });

// Disabled by aria-disabled, not the native attribute: a native disable drops focus to the body mid-choice in a browser.
async function toggle(): Promise<void> {
  if (props.disabled) return;
  open.value = !open.value;
  if (!open.value) return;
  await nextTick();
  panel.value?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus();
}

function closeToTrigger(): void {
  open.value = false;
  trigger.value?.focus();
}

function choose(to: FeatureStatus): void {
  emit('choose', to);
  closeToTrigger();
}
</script>

<template>
  <span class="inline-flex" @keydown.esc="closeToTrigger">
    <button ref="trigger" type="button" aria-haspopup="dialog" :aria-expanded="open" :aria-disabled="disabled" :class="TRIGGER_LOOK"
      :aria-label="`Change status of ${recordId}, now ${statusWords(status)}`" @click="toggle"><Pill :status="status" /><span aria-hidden="true">▾</span></button>
    <div v-if="open" ref="panel" role="dialog" :aria-label="`Move ${recordId}`" :class="PANEL_LOOK" :style="floatingStyles">
      <button v-for="choice in FEATURE_STATUSES" :key="choice" type="button" :class="`${QUIET_BUTTON_LOOK} text-left disabled:cursor-default disabled:opacity-35 disabled:hover:bg-transparent`" :disabled="choice === status"
        @click="choose(choice)">{{ statusWords(choice) }}{{ choice === status ? ' (now)' : '' }}</button>
    </div>
  </span>
</template>
