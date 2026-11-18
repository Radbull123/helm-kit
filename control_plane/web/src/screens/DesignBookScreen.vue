<script setup lang="ts">
// The design book: every part, drawn from fixed samples by the same components the screens use, so it cannot drift from them.
import ActionRow from '../components/ActionRow.vue';
import Box from '../components/Box.vue';
import Btn from '../components/Btn.vue';
import Card from '../components/Card.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import FilterBar from '../components/FilterBar.vue';
import type { FilterGroup } from '../components/filters';
import Hint from '../components/Hint.vue';
import Label from '../components/Label.vue';
import { CARDS_LOOK, CELL_LOOKS, MONO_LOOK, WORDS_FIELD_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import OwnBox from '../components/OwnBox.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import RecordLinks from '../components/RecordLinks.vue';
import ReplyFrame from '../components/ReplyFrame.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import Technical from '../components/Technical.vue';
import TextFilter from '../components/TextFilter.vue';
import TextLink from '../components/TextLink.vue';
import TokenText from '../components/TokenText.vue';
import WordsLabel from '../components/WordsLabel.vue';
import { DESIGN_PATH, recordPath } from '../paths';
import {
  CARD_LEAD, LEAD, RULES, SAMPLE_CARDS, SAMPLE_COLUMNS, SAMPLE_FACTS, SAMPLE_FILTER_PLACEHOLDER, SAMPLE_RECORD_LINKS, SAMPLE_HINT, SAMPLE_LABELS,
  SAMPLE_NOTE, SAMPLE_PROBLEM, SAMPLE_PR_BASE, SAMPLE_PRIORITIES, SAMPLE_REPLY_TEXT, SAMPLE_ROWS, SAMPLE_SECTIONS, SAMPLE_STATUSES, SAMPLE_STATUS_TOOLS,
  SAMPLE_TECHNICAL, SAMPLE_TOKENS, SWATCH_LOOKS, TOKEN_GROUPS,
} from './designBookSamples';

const LEAD_LOOK = '-mt-1.5 mb-0 max-w-[76ch] text-muted';  // .muted.lead (`.muted`, `.lead` in stylesheet.py)
const SAMPLE_GROUPS: readonly FilterGroup[] = [
  { name: 'Status', chips: SAMPLE_STATUS_TOOLS.map((tool) => ({ ...tool, to: DESIGN_PATH })) },
  { name: 'Text', chips: [] },
];
const ROW_OF_PARTS = 'flex flex-wrap items-center gap-1.5';  // .tools without a name (42)
</script>

<template>
  <Page>
    <h1>Design book</h1>
    <p :class="LEAD_LOOK">{{ LEAD }}</p>

    <h2>Rules</h2>
    <ul class="m-0 max-w-[80ch] list-disc pl-5"><li v-for="rule in RULES" :key="rule">{{ rule }}</li></ul>

    <h2>Colour tokens</h2>
    <div class="grid grid-cols-[repeat(auto-fit,minmax(210px,1fr))] gap-3">
      <Card v-for="group in TOKEN_GROUPS" :key="group.title">
        <template #title>{{ group.title }}</template>
        <div v-for="name in group.names" :key="name" class="flex items-center gap-2.5">
          <i :class="['block size-[34px] rounded-lg border border-line', SWATCH_LOOKS[name]]"></i>
          <span :class="MONO_LOOK">--{{ name }}</span>
        </div>
      </Card>
    </div>

    <h2>Status pill</h2>
    <div :class="ROW_OF_PARTS"><Pill v-for="status in SAMPLE_STATUSES" :key="status" :status="status" /></div>

    <h2>Priority and labels</h2>
    <div :class="ROW_OF_PARTS">
      <Pri v-for="priority in SAMPLE_PRIORITIES" :key="priority" :priority="priority" />
      <Label v-for="label in SAMPLE_LABELS" :key="label.text" :text="label.text" :hue="label.hue" />
    </div>

    <h2>Tool buttons (filter, sort)</h2>
    <FilterBar :groups="SAMPLE_GROUPS">
      <template #Text><TextFilter :action="DESIGN_PATH" :hidden="[]" text="" :placeholder="SAMPLE_FILTER_PLACEHOLDER" /></template>
    </FilterBar>

    <h2>Buttons</h2>
    <div :class="ROW_OF_PARTS">
      <Btn look="primary" type="button">Approve</Btn>
      <Btn type="button">Send as note, keep open</Btn>
      <Btn type="button">↓ Next</Btn>
      <Btn look="quiet" type="button">← List</Btn>
    </div>

    <h2>Card: one shape for every object</h2>
    <p :class="LEAD_LOOK">{{ CARD_LEAD }}</p>
    <div :class="CARDS_LOOK">
      <Card v-for="card in SAMPLE_CARDS" :key="card.id" :kind="card.kind" :record="{ id: card.id, kind: card.recordKind }" :priority="card.priority"
            :context="card.context" :foot="card.foot">
        <template #title>{{ card.title }}</template>
        <template #chips>
          <Pill :status="card.status" />
          <Label v-for="label in card.labels" :key="label.text" :text="label.text" :hue="label.hue" />
        </template>
      </Card>
    </div>

    <h2>Table with a sortable heading</h2>
    <DataTable>
      <template #head>
        <SortHeader v-for="column in SAMPLE_COLUMNS" :key="column.text" :text="column.text" :to="DESIGN_PATH" :direction="column.direction" />
      </template>
      <tr v-for="row in SAMPLE_ROWS" :key="row.id">
        <td><Pri :priority="row.priority" /></td>
        <td :class="CELL_LOOKS.id"><TextLink :to="recordPath(row)" mono>{{ row.id }}</TextLink></td>
        <td :class="CELL_LOOKS.title">{{ row.title }}</td>
        <td><Pill :status="row.status" /></td>
      </tr>
    </DataTable>

    <h2>Record text</h2>
    <p class="m-0"><TokenText :tokens="SAMPLE_TOKENS" :pr-url-base="SAMPLE_PR_BASE" /></p>

    <h2>Note</h2>
    <Note>{{ SAMPLE_NOTE }}</Note>

    <h2>Screen problem</h2>
    <ScreenProblem :error="SAMPLE_PROBLEM" bare />

    <h2>Text sections</h2>
    <Sections :sections="SAMPLE_SECTIONS"><template #body="{ section }">{{ section.text }}</template></Sections>

    <h2>Facts</h2>
    <Facts :rows="SAMPLE_FACTS">
      <template #value="{ row }">
        <Pill v-if="row.status" :status="row.status" />
        <TextLink v-else-if="row.record" :to="recordPath(row.record)">{{ row.record.id }}</TextLink>
        <template v-else>{{ row.text }}</template>
      </template>
    </Facts>

    <h2>Record links</h2>
    <p><RecordLinks :records="SAMPLE_RECORD_LINKS" /></p>

    <h2>Answer block (the same wherever a record is opened)</h2>
    <div class="flex flex-col gap-3.5">
      <ReplyFrame heading="Your answer">
        <Box>
          <template #label>The team recommends</template>
          <template #action><Btn look="primary" type="button">Approve</Btn></template>
          {{ SAMPLE_REPLY_TEXT }}
        </Box>
        <OwnBox>
          <WordsLabel text="Or write your own"><textarea aria-label="Your own words" :class="WORDS_FIELD_LOOK"></textarea></WordsLabel>
          <ActionRow>
            <Btn look="primary" type="button">Answer and close</Btn>
            <Btn type="button">Send as note, keep open</Btn>
          </ActionRow>
        </OwnBox>
        <Hint>{{ SAMPLE_HINT }}</Hint>
      </ReplyFrame>
    </div>

    <h2>Technical details</h2>
    <Technical>{{ SAMPLE_TECHNICAL }}</Technical>
  </Page>
</template>
