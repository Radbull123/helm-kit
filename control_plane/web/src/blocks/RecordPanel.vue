<script setup lang="ts">
// One record, the same on its own screen and in the Waiting pane: its text on the left, its facts in a rail. The empty `context`
// slot keeps a place for REL-021's context block.
import { computed } from 'vue';
import type { RecordView } from '../api/views';
import Box from '../components/Box.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK, MONO_LOOK, SECTION_HEADING_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import TextLink from '../components/TextLink.vue';
import TokenText from '../components/TokenText.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { recordPath } from '../paths';
import OwnerActionForm from './OwnerActionForm.vue';
import { boxesOwnText } from './ownerReply';
import { answerLine, heldSections, prSections, priorityOf, railFacts, recordLabels } from './recordFacts';

const props = defineProps<{ view: RecordView; prUrlBase: string | null; narrow?: boolean }>();
const RELATED_COLUMNS = ['Id', 'Status', 'Title', 'Created'] as const;
// The panel's headings carry their own look, so they read the same inside a Page and in the Waiting pane, which is none.
const HEADING_LOOK = 'mt-7 mb-2.5 text-[13px] font-semibold uppercase tracking-[.06em] text-muted';
const META_LOOK = 'flex flex-wrap items-center gap-2 text-[13px] text-muted';
const reply = computed(() => props.view.reply ?? undefined);
const priority = computed(() => priorityOf(props.view.facts));
const { session } = useOwnerSession();
// The approve box shows the bound record's own text, so the record does not show that section twice.
const ownInBox = computed(() => session.value?.state === 'unlocked' && reply.value !== undefined && boxesOwnText(reply.value));
const shownSections = computed(() => props.view.sections.filter((section) =>
  !(ownInBox.value && reply.value?.bound_id === props.view.id && section.name === reply.value.bound_section)));
const textSections = computed(() => [...shownSections.value, ...prSections(props.view.prs), ...heldSections(reply.value)]);
</script>

<template>
  <article :class="['grid items-start gap-8', narrow ? 'grid-cols-1' : 'grid-cols-[minmax(0,1fr)_300px] max-wide:grid-cols-1']">
    <div>
      <div :class="META_LOOK"><span :class="MONO_LOOK">{{ view.id }}</span><span>{{ view.kind_label }} · {{ view.module }}</span></div>
      <h1 class="mt-0 mb-2.5 text-balance text-[21px] leading-[1.3] font-[650] text-strong"><TokenText :tokens="view.title" :pr-url-base="prUrlBase" /></h1>
      <div :class="META_LOOK">
        <Pri v-if="priority" :priority="priority" />
        <Pill :status="view.status" />
        <Label v-for="label in recordLabels(view.facts)" :key="label.text" :text="label.text" :hue="label.hue" />
        <span v-if="view.created">created {{ view.created }}</span>
      </div>
      <Sections :sections="textSections">
        <template #body="{ section }"><TokenText :tokens="section.tokens" :pr-url-base="prUrlBase" /></template>
      </Sections>
      <template v-if="view.kind === 'question'">
        <h2 :class="HEADING_LOOK">Answer</h2>
        <Note v-if="!view.answer">No answer yet.</Note>
        <Box v-else>
          <template #label><TokenText :tokens="answerLine(view.answer)" :pr-url-base="prUrlBase" /></template>
          <TokenText :tokens="view.answer.text" :pr-url-base="prUrlBase" />
        </Box>
      </template>
      <template v-if="reply && reply.bound_id !== view.id">
        <h3 :class="SECTION_HEADING_LOOK">From <TextLink :to="recordPath({ id: reply.bound_id, kind: reply.bound_kind })">{{ reply.bound_id }}</TextLink></h3>
        <Sections :sections="reply.bound_sections ?? []">
          <template #body="{ section }"><TokenText :tokens="section.tokens" :pr-url-base="prUrlBase" /></template>
        </Sections>
      </template>
      <OwnerActionForm v-if="reply" :key="`${reply.id}:${reply.rec_tag}`" :item="reply" :pr-url-base="prUrlBase" />
      <template v-for="group in view.related" :key="group.relation">
        <h2 :class="HEADING_LOOK">{{ group.label }}<span :class="HEADING_COUNT_LOOK">{{ group.items.length }}</span></h2>
        <DataTable>
          <template #head><SortHeader v-for="column in RELATED_COLUMNS" :key="column" :text="column" /></template>
          <tr v-for="entry in group.items" :key="entry.id">
            <td :class="CELL_LOOKS.id"><TextLink :to="recordPath(entry)" mono>{{ entry.id }}</TextLink></td>
            <td><Pill :status="entry.status" /></td>
            <td :class="CELL_LOOKS.title">{{ entry.title }}</td>
            <td :class="CELL_LOOKS.num">{{ entry.created }}</td>
          </tr>
        </DataTable>
      </template>
      <slot name="context" />
    </div>
    <aside :class="['rounded-xl border border-line bg-card p-4', narrow ? '' : 'sticky top-[62px] max-wide:static']">
      <Facts :rows="railFacts(view.facts)"><template #value="{ row }"><TokenText :tokens="row.tokens" :pr-url-base="prUrlBase" /></template></Facts>
    </aside>
  </article>
</template>
