<script setup lang="ts">
// The three verdicts of one digest card. ok goes to its preview at once; no and narrow first open one box for the owner's words.
// The form around keeps the words and which box is open: these buttons are drawn anew after each of its steps.
import { computed } from 'vue';
import { WORDS_MAX_LENGTH } from '../api/owner';
import { PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK, WORDS_BOX_LOOK } from './ownerLooks';
import type { VerdictChoice } from './replyOffer';

defineProps<{ sending: boolean }>();
const emit = defineEmits<{ choose: [verdict: VerdictChoice] }>();
const words = defineModel<string>({ required: true });
const WORDED = [
  { verdict: 'no', button: '✕ no, the answer is…', asks: 'The correct answer' },
  { verdict: 'clarify', button: 'Narrow it…', asks: 'The narrower rule' },
] as const;
const opened = defineModel<VerdictChoice>('opened');
const box = computed(() => WORDED.find((worded) => worded.verdict === opened.value));
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <button type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="emit('choose', 'ok')">✓ ok</button>
    <button v-for="worded in WORDED" :key="worded.verdict" type="button" :class="QUIET_BUTTON_LOOK" :disabled="sending"
      :aria-expanded="opened === worded.verdict" @click="opened = opened === worded.verdict ? undefined : worded.verdict">{{ worded.button }}</button>
  </div>
  <div v-if="box">
    <label class="text-[13px] text-muted">{{ box.asks }}
      <textarea v-model="words" name="words" :maxlength="WORDS_MAX_LENGTH" :class="WORDS_BOX_LOOK"></textarea>
    </label>
    <button type="button" class="mt-3" :class="PRIMARY_BUTTON_LOOK" :disabled="sending || !words.trim()" @click="emit('choose', box.verdict)">Preview</button>
  </div>
</template>
