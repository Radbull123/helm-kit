<script setup lang="ts">
// What the owner is asked about the opened item, read-only: the question, its options, what an answer or a verdict
// approves, the answer a lead holds, and the page to answer on; each text links the ids its own record names.
import { computed } from 'vue';
import type { WaitingEntry } from '../api/resources';
import { BTN_BASE, BTN_LOOKS } from '../components/looks';
import Sections from '../components/Sections.vue';
import TextLink from '../components/TextLink.vue';
import { answerPagePath } from '../paths';
import type { PrLinking } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import { approvedOf, heldOf, optionsOf, questionOf, type AskedText } from './waitingView';

const props = defineProps<{ entry: WaitingEntry; linking: PrLinking }>();
const ASKED_LABEL = 'What you are asked';
const QUESTION_HEADING = 'Question';
const OPTIONS_HEADING = 'Options';
const RECOMMENDED_HEADING = 'The team recommends';
const VERDICT_HEADING = 'This decision waits for your approval';
const HELD_HEADING = 'Held answer';
const ANSWER_LINK = 'Your answer ↗';
const VERDICT_LINK = 'Your verdict ↗';
const ANSWER_LOOK = `${BTN_BASE} ${BTN_LOOKS.plain} mt-4`;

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
      <template #body="{ section }"><RecordText :text="section.text" :mentions="section.source.mentions" :linking="linking" /></template>
    </Sections>
    <TextLink :to="answerPagePath(entry.record.id)" :look="ANSWER_LOOK">{{ entry.verdict ? VERDICT_LINK : ANSWER_LINK }}</TextLink>
  </section>
</template>
