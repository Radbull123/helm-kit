<script setup lang="ts">
// What the owner decides: the options the record was asked with, then the team's pick, its points as rows and the rest as written; and, on
// an escalated question, where it is escalated.
import { computed } from 'vue';
import type { NamedIds } from '../api/resources';
import Label from '../components/Label.vue';
import { BOX_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import RecordLink from '../components/RecordLink.vue';
import type { PrLinking } from './recordParts';
import RecordText from './RecordText.vue';
import { optionRows, splitPick, type SourcedText } from './teamPick';

// text: null when this page does not hold the text the owner would decide on, so none is shown in its place.
const props = defineProps<{ text: string | null; named: NamedIds; options: SourcedText | null; escalation: string | null; linking: PrLinking }>();
const HEADING = "What you decide · team's pick";
const PICK_LABEL = "team's pick";
const POINT_LOOK = 'mt-2 flex justify-between gap-4 rounded-xl border border-line bg-card px-4 py-3 text-strong wrap-anywhere';
const split = computed(() => (props.text === null ? undefined : splitPick(props.text)));
</script>

<template>
  <section :aria-label="HEADING">
    <h2>{{ HEADING }}</h2>
    <ul v-if="options" :class="[BOX_LOOK, 'mb-0 list-none divide-y divide-line p-0 text-strong']">
      <li v-for="(option, position) in optionRows(options.text)" :key="position" class="whitespace-pre-wrap px-4 py-2.5 wrap-anywhere">
        <RecordText :text="option" :named="options.source" :linking="linking" />
      </li>
    </ul>
    <Note v-if="split === null">The team gave no recommendation.</Note>
    <template v-else-if="split">
      <ul v-if="split.points.length" class="m-0 list-none p-0">
        <li v-for="(point, position) in split.points" :key="position" :class="POINT_LOOK">
          <RecordText :text="point.decided" :named="named" :linking="linking" class="min-w-0" />
          <RecordText :text="point.pick" :named="named" :linking="linking" class="max-w-[45%] shrink-0 text-right font-semibold text-s-green" />
        </li>
      </ul>
      <p v-if="split.rest" class="m-0 mt-3 max-w-[76ch] whitespace-pre-wrap wrap-anywhere"><Label v-if="options" :text="PICK_LABEL" hue="purple" class="mr-2" /><RecordText :text="split.rest" :named="named" :linking="linking" /></p>
    </template>
    <p v-if="escalation" class="m-0 mt-2 text-[13px] text-muted">This question is escalated as <RecordLink :target="{ kind: 'escalation', id: escalation }" mono>{{ escalation }}</RecordLink>.</p>
  </section>
</template>
