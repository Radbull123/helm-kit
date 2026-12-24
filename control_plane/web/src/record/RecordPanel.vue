<script setup lang="ts">
// One record in the design book's look: its title, state, bottom line and checklist, what its page asks or was answered, then everything else
// it holds in Details, closed; its facts in a rail beside it, or under it when stacked.
import { computed } from 'vue';
import type { RecordReply } from '../api/resources';
import Box from '../components/Box.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import Label from '../components/Label.vue';
import { CELL_LOOKS, FOCUS_LOOK, HEADING_COUNT_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import Pri from '../components/Pri.vue';
import RecordLink from '../components/RecordLink.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import RecordChecklist from './RecordChecklist.vue';
import { BRIEF_LABEL, briefText } from './briefOf';
import { bottomLineOf, factsOf, givenAnswerOf, kindLabel, priorityOf, SUMMARY_LABEL, textSectionsOf, type TextSection } from './recordFacts';
import { createdDay, labelsOf } from './recordLabels';
import type { PrLinking } from './recordParts';
import RecordState from './RecordState.vue';
import RecordText from './RecordText.vue';
import { shownTitle } from './recordTitle';
import { groupsOf } from './relatedGroups';
import { pickOf, type SourcedText } from './teamPick';

type NamedText = TextSection & SourcedText;

// others: texts of other records that belong with this one, drawn in Details beside its own.
const props = defineProps<{ reply: RecordReply; linking: PrLinking; stacked?: boolean; others?: readonly NamedText[] }>();
const RELATED_COLUMNS = ['Id', 'Status', 'Title', 'Created'] as const;
const PRS_SECTION = 'PRs';
const PR_SEPARATOR = ' ';
const NAMED_SECTION = 'Ids it names';
const ID_SEPARATOR = ', ';
const QUESTION_SECTION = 'Question';
const DECISION_SECTION = 'Decision';
const DETAILS_LABEL = 'Details · full text, ids and sources';
const DETAILS_LOOK = `cursor-pointer text-[12px] font-semibold uppercase tracking-[.06em] text-muted ${FOCUS_LOOK}`;
// Page's h1 and h2 looks set the title's and the headings' size, weight and colour, as main's `.page h1` did; the title adds what Page's lacks.
const TITLE_LOOK = 'text-balance leading-[1.3]';
const priority = computed(() => priorityOf(props.reply));
const bottomLine = computed(() => bottomLineOf(props.reply));
const created = computed(() => createdDay(props.reply.created_at));
// Display context, apart from the record's own sections: no owner reply binds to it.
const brief = computed(() => briefText(props.reply));
const given = computed(() => givenAnswerOf(props.reply));
// The PRs' numbers are written as #N and the ids as written, so each links exactly when a record text's would.
const sections = computed(() => {
  const { reply, others = [] } = props;
  const own = (name: string, text: string): NamedText => ({ name, text, source: reply });
  const lists = [own(PRS_SECTION, reply.prs.map((number) => `#${number}`).join(PR_SEPARATOR)),
    own(NAMED_SECTION, [...reply.mentions, ...reply.acceptance_mentions].map((ref) => ref.id).join(ID_SEPARATOR))];
  return [...textSectionsOf(reply).map(({ name, text }) => own(name, text)), ...others, ...lists.filter((list) => list.text !== '')];
});
// With no bottom line, what the page is about stands open in the Summary's place: the Question of a question or an escalation, or a
// decision's own Decision, unless the pick block shows that statement or the heading is the statement itself. Details holds it all the same.
const opened = computed(() => {
  let name: string | undefined = QUESTION_SECTION;
  if (props.reply.kind === 'decision') name = pickOf(props.reply) || props.reply.title === null ? undefined : DECISION_SECTION;
  return sections.value.filter((section) => section.name === name);
});
</script>

<template>
  <article :class="['grid items-start gap-8', stacked ? 'grid-cols-1' : 'grid-cols-[minmax(0,1fr)_300px] max-wide:grid-cols-1']">
    <div>
      <div :class="ROW_LOOK"><span :class="MONO_LOOK">{{ reply.id }}</span><span>{{ kindLabel(reply.kind) }} · {{ reply.module }}</span></div>
      <h1 :class="TITLE_LOOK"><RecordText :text="shownTitle(reply)" :named="reply" :linking="linking" /></h1>
      <div :class="ROW_LOOK">
        <Pri v-if="priority" :priority="priority" />
        <slot name="turn" />
        <slot name="state"><RecordState :summary="reply" /></slot>
        <Label v-for="(label, position) in labelsOf(reply)" :key="position" :text="label.text" :hue="label.hue" />
        <span v-if="created">created {{ created }}</span>
      </div>
      <Box v-if="bottomLine" class="mb-3" role="region" :aria-label="SUMMARY_LABEL">
        <template #label>{{ SUMMARY_LABEL }}</template>
        <RecordText :text="bottomLine" :named="reply" :linking="linking" />
      </Box>
      <Sections v-else :sections="opened">
        <template #body="{ section }"><RecordText :text="section.text" :named="section.source" :linking="linking" /></template>
      </Sections>
      <RecordChecklist v-if="reply.checklist" :key="reply.id" :reply="reply" :linking="linking" />
      <!-- What the owner decides, then his answer. -->
      <slot />
      <template v-if="given">
        <h2>Answer</h2>
        <Box>
          <template #label><RecordText :text="given.line" :named="reply" :linking="linking" /></template>
          <RecordText :text="given.text" :named="reply" :linking="linking" />
        </Box>
      </template>
      <!-- Keyed, so the next record drawn here opens with its own Details closed. -->
      <details :key="reply.id" class="mt-7 border-t border-line pt-3.5">
        <summary :class="DETAILS_LOOK">{{ DETAILS_LABEL }}</summary>
        <Sections :sections="sections">
          <template #body="{ section }"><RecordText :text="section.text" :named="section.source" :linking="linking" /></template>
        </Sections>
        <Box v-if="brief" role="region" :aria-label="BRIEF_LABEL">
          <template #label>{{ BRIEF_LABEL }}</template>
          {{ brief }}
        </Box>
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
      </details>
      <slot name="history" />
    </div>
    <aside :class="['rounded-xl border border-line bg-card p-4', stacked ? '' : 'sticky top-[62px] max-wide:static']">
      <Facts :rows="factsOf(reply)">
        <template #value="{ row }"><RecordText :text="row.text" :named="reply" :linking="linking" /></template>
      </Facts>
    </aside>
  </article>
</template>
