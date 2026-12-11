<script setup lang="ts">
// One record in the design book's look, laid out as main's record page was: its text, then its facts in a rail beside it, or under it when stacked.
import { computed } from 'vue';
import type { RecordReply } from '../api/resources';
import Box from '../components/Box.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, HEADING_COUNT_LOOK, MARK_LINE_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import RecordLink from '../components/RecordLink.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import { answerLine, factsOf, kindLabel, priorityOf, textSectionsOf } from './recordFacts';
import { isRetired, RETIRED_STATE } from '../lists/recordGroups';
import { createdDay, labelsOf, retiredAcceptanceOf, retiredLine, stateOf } from './recordLabels';
import type { PrLinking } from './recordParts';
import RecordText from './RecordText.vue';
import { shownTitle } from './recordTitle';
import { groupsOf } from './relatedGroups';

// showRetired defaults to false, so the Waiting pane and the Reply screen's bound record hide linked retired records.
const props = defineProps<{ reply: RecordReply; linking: PrLinking; stacked?: boolean; showRetired?: boolean }>();
const RELATED_COLUMNS = ['Id', 'Status', 'Title', 'Created'] as const;
const PRS_SECTION = 'PRs';
const PR_SEPARATOR = ' ';
// Page's h1 and h2 looks set the title's and the headings' size, weight and colour, as main's `.page h1` did; the title adds what Page's lacks.
const TITLE_LOOK = 'text-balance leading-[1.3]';
const priority = computed(() => priorityOf(props.reply));
const created = computed(() => createdDay(props.reply.created_at));
const groups = computed(() => groupsOf(props.reply.related, props.showRetired));
// The PRs section's numbers are written as #N, so they link exactly when a record text's would.
const sections = computed(() => {
  const prs = props.reply.prs.map((number) => `#${number}`).join(PR_SEPARATOR);
  return [...textSectionsOf(props.reply), ...retiredAcceptanceOf(props.reply), ...(prs ? [{ name: PRS_SECTION, text: prs }] : [])];
});
</script>

<template>
  <article :class="['grid items-start gap-8', stacked ? 'grid-cols-1' : 'grid-cols-[minmax(0,1fr)_300px] max-wide:grid-cols-1']">
    <div>
      <div :class="ROW_LOOK"><span :class="MONO_LOOK">{{ reply.id }}</span><span>{{ kindLabel(reply.kind) }} · {{ reply.module }}</span></div>
      <h1 :class="TITLE_LOOK"><RecordText :text="shownTitle(reply)" :named="reply" :linking="linking" /></h1>
      <div :class="ROW_LOOK">
        <Pri v-if="priority" :priority="priority" />
        <Pill :status="stateOf(reply)" />
        <Pill v-if="isRetired(reply)" :status="RETIRED_STATE" />
        <Label v-for="(label, position) in labelsOf(reply)" :key="position" :text="label.text" :hue="label.hue" />
        <span v-if="created">created {{ created }}</span>
        <RecordText v-if="isRetired(reply)" :text="retiredLine(reply.fields)" :named="reply" :linking="linking" />
      </div>
      <Sections :sections="sections">
        <template #body="{ section }"><RecordText :text="section.text" :named="reply" :linking="linking" /></template>
      </Sections>
      <template v-if="reply.kind === 'question'">
        <h2>Answer</h2>
        <Note v-if="!reply.answer">No answer yet.</Note>
        <Box v-else>
          <template #label><RecordText :text="answerLine(reply.answer)" :named="reply" :linking="linking" /></template>
          <RecordText :text="reply.answer.text" :named="reply" :linking="linking" />
        </Box>
      </template>
      <template v-for="group in groups" :key="group.relation">
        <h2>{{ group.label }}<span :class="HEADING_COUNT_LOOK">{{ group.items.length }}</span></h2>
        <DataTable>
          <template #head><SortHeader v-for="column in RELATED_COLUMNS" :key="column" :text="column" /></template>
          <tr v-for="entry in group.items" :key="entry.id">
            <td :class="CELL_LOOKS.id"><RecordLink :target="entry" mono>{{ entry.id }}</RecordLink></td>
            <td><Pill :status="stateOf(entry)" /><Pill v-if="isRetired(entry)" :status="RETIRED_STATE" class="ml-1.5" /></td>
            <td :class="CELL_LOOKS.title">{{ shownTitle(entry) }}<div v-if="isRetired(entry)" :class="MARK_LINE_LOOK">{{ retiredLine(entry.fields) }}</div></td>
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
