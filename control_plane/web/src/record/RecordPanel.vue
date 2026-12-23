<script setup lang="ts">
// One record in the design book's look: its title, its bottom line when it has one, its text, then its facts in a rail beside it, or under it when stacked.
import { computed } from 'vue';
import type { RecordReply } from '../api/resources';
import Box from '../components/Box.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Pri from '../components/Pri.vue';
import RecordLink from '../components/RecordLink.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import RecordChecklist from './RecordChecklist.vue';
import { BRIEF_LABEL, briefText } from './briefOf';
import { answerLine, bottomLineOf, factsOf, kindLabel, priorityOf, SUMMARY_LABEL, textSectionsOf } from './recordFacts';
import { createdDay, labelsOf } from './recordLabels';
import type { PrLinking } from './recordParts';
import RecordState from './RecordState.vue';
import RecordText from './RecordText.vue';
import { shownTitle } from './recordTitle';
import { groupsOf } from './relatedGroups';

const props = defineProps<{ reply: RecordReply; linking: PrLinking; stacked?: boolean }>();
const RELATED_COLUMNS = ['Id', 'Status', 'Title', 'Created'] as const;
const PRS_SECTION = 'PRs';
const PR_SEPARATOR = ' ';
// Page's h1 and h2 looks set the title's and the headings' size, weight and colour, as main's `.page h1` did; the title adds what Page's lacks.
const TITLE_LOOK = 'text-balance leading-[1.3]';
const priority = computed(() => priorityOf(props.reply));
const bottomLine = computed(() => bottomLineOf(props.reply));
const created = computed(() => createdDay(props.reply.created_at));
// Display context, apart from the record's own sections: no owner reply binds to it.
const brief = computed(() => briefText(props.reply));
// The PRs section's numbers are written as #N, so they link exactly when a record text's would.
const sections = computed(() => {
  const prs = props.reply.prs.map((number) => `#${number}`).join(PR_SEPARATOR);
  return [...textSectionsOf(props.reply), ...(prs ? [{ name: PRS_SECTION, text: prs }] : [])];
});
</script>

<template>
  <article :class="['grid items-start gap-8', stacked ? 'grid-cols-1' : 'grid-cols-[minmax(0,1fr)_300px] max-wide:grid-cols-1']">
    <div>
      <div :class="ROW_LOOK"><span :class="MONO_LOOK">{{ reply.id }}</span><span>{{ kindLabel(reply.kind) }} · {{ reply.module }}</span></div>
      <h1 :class="TITLE_LOOK"><RecordText :text="shownTitle(reply)" :named="reply" :linking="linking" /></h1>
      <Box v-if="bottomLine" class="mb-3" role="region" :aria-label="SUMMARY_LABEL">
        <template #label>{{ SUMMARY_LABEL }}</template>
        <RecordText :text="bottomLine" :named="reply" :linking="linking" />
      </Box>
      <div :class="ROW_LOOK">
        <Pri v-if="priority" :priority="priority" />
        <slot name="state"><RecordState :summary="reply" /></slot>
        <Label v-for="(label, position) in labelsOf(reply)" :key="position" :text="label.text" :hue="label.hue" />
        <span v-if="created">created {{ created }}</span>
      </div>
      <RecordChecklist v-if="reply.checklist" :key="reply.id" :reply="reply" :linking="linking" />
      <Sections :sections="sections">
        <template #body="{ section }"><RecordText :text="section.text" :named="reply" :linking="linking" /></template>
      </Sections>
      <Box v-if="brief" role="region" :aria-label="BRIEF_LABEL">
        <template #label>{{ BRIEF_LABEL }}</template>
        {{ brief }}
      </Box>
      <template v-if="reply.kind === 'question'">
        <h2>Answer</h2>
        <Note v-if="!reply.answer">No answer yet.</Note>
        <Box v-else>
          <template #label><RecordText :text="answerLine(reply.answer)" :named="reply" :linking="linking" /></template>
          <RecordText :text="reply.answer.text" :named="reply" :linking="linking" />
        </Box>
      </template>
      <slot />
      <template v-for="group in groupsOf(reply.related)" :key="group.relation">
        <h2>{{ group.label }}<span :class="HEADING_COUNT_LOOK">{{ group.items.length }}</span></h2>
        <DataTable>
          <template #head><SortHeader v-for="column in RELATED_COLUMNS" :key="column" :text="column" /></template>
          <tr v-for="entry in group.items" :key="entry.id">
            <td :class="CELL_LOOKS.id"><RecordLink :target="entry" mono>{{ entry.id }}</RecordLink></td>
            <td><RecordState :summary="entry" /></td>
            <td :class="CELL_LOOKS.title">{{ shownTitle(entry) }}</td>
            <td :class="CELL_LOOKS.num">{{ createdDay(entry.created_at) }}</td>
          </tr>
        </DataTable>
      </template>
    </div>
    <aside :class="['rounded-xl border border-line bg-card p-4', stacked ? '' : 'sticky top-[62px] max-wide:static']">
      <Facts :rows="factsOf(reply)">
        <template #value="{ row }"><RecordText :text="row.text" :named="reply" :linking="linking" /></template>
      </Facts>
    </aside>
  </article>
</template>
