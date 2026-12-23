<script setup lang="ts">
// One decision that waits for the owner's verdict: its title, its plain line, what it answers and from which precedent, and the
// owner's form under them.
import { computed } from 'vue';
import type { DigestDayView } from '../api/resources';
import Label from '../components/Label.vue';
import { CARD_LOOK, CARD_TITLE_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import OwnerReply from '../owner/OwnerReply.vue';

const props = defineProps<{ decision: DigestDayView['waiting'][number] }>();
// settled: a sent verdict was written, or may have been; a refused one was not.
const emit = defineEmits<{ sent: []; settled: [] }>();
const title = computed(() => props.decision.title ?? props.decision.line);
const source = computed(() => {
  const { id, question, precedents } = props.decision;
  return [id, ...(question === null ? [] : [`answers ${question}`]),
    ...(precedents.length === 0 ? [] : [`from your precedent ${precedents.join(', ')}`])].join(' · ');
});
</script>

<template>
  <article :aria-label="decision.id" :class="[CARD_LOOK, 'wrap-anywhere']">
    <div :class="ROW_LOOK">
      <span :class="CARD_TITLE_LOOK">{{ title }}</span>
      <Label v-if="decision.marker" :text="decision.marker" class="whitespace-normal!" />
    </div>
    <p v-if="decision.line !== title" class="m-0">{{ decision.line }}</p>
    <div :class="[MONO_LOOK, 'text-muted']">{{ source }}</div>
    <OwnerReply :id="decision.id" compact decidable :next-link="false" @sent="emit('sent')" @written="emit('settled')"
      @unanswered="emit('settled')" />
  </article>
</template>
