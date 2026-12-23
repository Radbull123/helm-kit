<script setup lang="ts">
// The three verdicts of one digest card. ok goes to its preview at once; no and narrow first open one box for the owner's words,
// which the form around keeps.
import { shallowRef } from 'vue';
import { PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK, WORDS_BOX_LOOK } from './ownerLooks';
import { WORDS_MAX_LENGTH } from './ownerSentences';
import type { VerdictChoice } from './replyOffer';

defineProps<{ sending: boolean }>();
const emit = defineEmits<{ choose: [verdict: VerdictChoice] }>();
const words = defineModel<string>({ required: true });
const WORDED = [
  { verdict: 'no', button: '✕ no, the answer is…', asks: 'The correct answer' },
  { verdict: 'clarify', button: 'Narrow it…', asks: 'The narrower rule' },
] as const;
const opened = shallowRef<(typeof WORDED)[number]>();  // shallow, so it stays equal to the row it was set to
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <button type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" @click="emit('choose', 'ok')">✓ ok</button>
    <button v-for="worded in WORDED" :key="worded.verdict" type="button" :class="QUIET_BUTTON_LOOK" :disabled="sending"
      :aria-expanded="opened === worded" @click="opened = opened === worded ? undefined : worded">{{ worded.button }}</button>
  </div>
  <div v-if="opened">
    <label class="text-[13px] text-muted">{{ opened.asks }}
      <textarea v-model="words" name="words" :maxlength="WORDS_MAX_LENGTH" :class="WORDS_BOX_LOOK"></textarea>
    </label>
    <button type="button" class="mt-3" :class="PRIMARY_BUTTON_LOOK" :disabled="sending || !words.trim()" @click="emit('choose', opened.verdict)">Preview</button>
  </div>
</template>
