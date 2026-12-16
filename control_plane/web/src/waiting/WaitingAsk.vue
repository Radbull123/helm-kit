<script setup lang="ts">
// What the owner is asked about the opened item, then his reply: the question, its options, what an answer or a verdict
// approves and the answer a lead holds, each text linking the ids its own record names, and the reply form under them.
import { computed } from 'vue';
import type { WaitingEntry } from '../api/resources';
import Sections from '../components/Sections.vue';
import OwnerReply from '../owner/OwnerReply.vue';
import type { PrLinking } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import { approvedOf, heldOf, optionsOf, questionOf, type AskedText } from './waitingView';

const props = defineProps<{ entry: WaitingEntry; linking: PrLinking }>();
const emit = defineEmits<{ sent: [] }>();
const ASKED_LABEL = 'What you are asked';
const QUESTION_HEADING = 'Question';
const OPTIONS_HEADING = 'Options';
const RECOMMENDED_HEADING = 'The team recommends';
const VERDICT_HEADING = 'This decision waits for your approval';
const HELD_HEADING = 'Held answer';

interface AskedSection extends AskedText {
  readonly name: string;
}

function named(name: string, asked: AskedText | null): readonly AskedSection[] {
  return asked === null ? [] : [{ name, ...asked }];
}

const sections = computed<readonly AskedSection[]>(() => {
  const options = optionsOf(props.entry);
  const held = heldOf(props.entry);
  const fromElsewhere = options !== null && options.source.id !== props.entry.record.id;
  return [
    ...named(QUESTION_HEADING, questionOf(props.entry)),
    ...named(fromElsewhere ? `${OPTIONS_HEADING} from ${options.source.id}` : OPTIONS_HEADING, options),
    ...named(props.entry.verdict ? VERDICT_HEADING : RECOMMENDED_HEADING, approvedOf(props.entry)),
    ...named(`${HELD_HEADING} ${held?.source.id ?? ''}`, held),
  ];
});
</script>

<template>
  <section :aria-label="ASKED_LABEL" class="mb-6 rounded-xl border border-line bg-card px-4 pb-4">
    <Sections :sections="sections">
      <template #body="{ section }"><RecordText :text="section.text" :named="section.source" :linking="linking" /></template>
    </Sections>
    <!-- Every Waiting item waits on the owner, and the pane's own Next moves on, so the form links no next item of its own. -->
    <OwnerReply :key="entry.record.id" :id="entry.record.id" decidable :next-link="false" @sent="emit('sent')" />
  </section>
</template>
