<script setup lang="ts">
// The design book: the shared parts drawn from invented samples, so a screen and the book show one look.
import { computed, provide } from 'vue';
import Box from '../components/Box.vue';
import Card from '../components/Card.vue';
import DataTable from '../components/DataTable.vue';
import Facts from '../components/Facts.vue';
import Foot from '../components/Foot.vue';
import HoverCard from '../components/HoverCard.vue';
import { HOVER_CARD_READER } from '../components/hoverCardReader';
import Label from '../components/Label.vue';
import ListCell from '../components/ListCell.vue';
import { BTN_BASE, BTN_LOOKS, CARDS_LOOK, FOCUS_LOOK, LABEL_LOOKS, MONO_LOOK, PILL_LOOKS, PRI_LOOKS, SEVERITY_HUES } from '../components/looks';
import Note from '../components/Note.vue';
import OwnerAccess from '../components/OwnerAccess.vue';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import RecordLink from '../components/RecordLink.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import Sections from '../components/Sections.vue';
import SortHeader from '../components/SortHeader.vue';
import TextFilter from '../components/TextFilter.vue';
import TextLink from '../components/TextLink.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import TopBar from '../components/TopBar.vue';
import PartSample from '../design/PartSample.vue';
import {
  BOOK_RULES, CELL_HEADINGS, colourTokens, lookNames, SAMPLE_CARDS, SAMPLE_EXTERNAL_LINK, SAMPLE_FACTS, SAMPLE_GLANCES, SAMPLE_LINK_TARGET, SAMPLE_NAV, SAMPLE_NAV_CURRENT,
  SAMPLE_LOCK_REFUSAL, SAMPLE_OWNER_LINES, SAMPLE_PROBLEMS, SAMPLE_ROWS, SAMPLE_SECTIONS, SAMPLE_TOOL_ROWS, UNLISTED_PRIORITIES, UNLISTED_STATUS,
} from '../design/samples';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import type { ListCellKind } from '../lists/listColumns';
import type { SortDirection } from '../lists/sortChoice';
import { PRIMARY_BUTTON_LOOK, WORDS_BOX_LOOK } from '../owner/ownerLooks';
import { QUESTIONS_PATH } from '../paths';
import themeText from '../styles/theme.css?raw';

// The frame's sentence must not hide a sample: the book shows every problem sentence there is.
provide(FRAME_PROBLEM_SENTENCE, computed(() => undefined));
// The book's ids are plain links even inside the app's frame: a sample reads nothing.
provide(HOVER_CARD_READER, null);

const swatches = colourTokens(themeText).map((name) => ({ name, style: { background: `var(--color-${name})` } }));
const pillSamples = [...lookNames(PILL_LOOKS), UNLISTED_STATUS];
const prioritySamples = [...lookNames(PRI_LOOKS), ...UNLISTED_PRIORITIES];
const labelHues = lookNames(LABEL_LOOKS);
const buttonLooks = lookNames(BTN_LOOKS);
const cellKinds = lookNames(CELL_HEADINGS);
// The first heading sorted up, the second down, the last with no link; the rest are links, unsorted.
const SAMPLE_SORTS: readonly SortDirection[] = ['asc', 'desc'];
function sortAddress(kind: ListCellKind, position: number): string | undefined {
  return position === cellKinds.length - 1 ? undefined : `${QUESTIONS_PATH}?sort=${kind}`;
}
</script>

<template>
  <Page>
    <h1>Design book</h1>
    <p class="text-[13px] text-muted">The parts every screen is built from, drawn by those same parts from invented samples. A part with no sample here fails a test.</p>
    <PartSample title="Rules" :parts="[]">
      <ul class="m-0 list-disc pl-5 text-[13.5px]"><li v-for="rule in BOOK_RULES" :key="rule">{{ rule }}</li></ul>
    </PartSample>
    <PartSample title="Colour tokens" :parts="[]">
      <div class="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-2">
        <div v-for="swatch in swatches" :key="swatch.name" class="flex items-center gap-2">
          <span class="inline-block size-6 flex-none rounded-md border border-line" :style="swatch.style"></span>
          <span :class="MONO_LOOK">--color-{{ swatch.name }}</span>
        </div>
      </div>
    </PartSample>
    <PartSample title="Status pill" :parts="['Pill']" note="The last pill is a status no look names, in the fallback look.">
      <div class="flex flex-wrap gap-2"><Pill v-for="status in pillSamples" :key="status" :status="status" /></div>
    </PartSample>
    <PartSample title="Labels" :parts="['Label']" note="The last four are a task's severities, each in its hue.">
      <div class="flex flex-wrap gap-2">
        <Label v-for="hue in labelHues" :key="hue" :text="hue" :hue="hue" />
        <Label v-for="(hue, severity) in SEVERITY_HUES" :key="severity" :text="severity" :hue="hue" />
      </div>
    </PartSample>
    <PartSample title="Priority" :parts="['Pri']" note="P3 and no priority take the fallback look; no priority reads as a dash.">
      <div class="flex flex-wrap gap-2"><Pri v-for="(priority, position) in prioritySamples" :key="position" :priority="priority" /></div>
    </PartSample>
    <PartSample title="Button looks" :parts="[]">
      <div class="flex flex-wrap gap-2">
        <button v-for="look in buttonLooks" :key="look" type="button" :class="[BTN_BASE, BTN_LOOKS[look], FOCUS_LOOK]">{{ look }}</button>
        <button type="button" :class="PRIMARY_BUTTON_LOOK">Approve</button>
      </div>
      <textarea readonly aria-label="The owner's words box" :class="WORDS_BOX_LOOK">Retry once, then email the creator.</textarea>
    </PartSample>
    <PartSample title="Links" :parts="['TextLink']">
      <div class="flex flex-wrap gap-4 text-[13.5px]">
        <TextLink :to="QUESTIONS_PATH">A screen of the app</TextLink>
        <TextLink :to="SAMPLE_EXTERNAL_LINK" external>A page elsewhere</TextLink>
        <TextLink to="/tasks/TASK-001" mono>TASK-001</TextLink>
      </div>
    </PartSample>
    <PartSample title="Top bar" :parts="['TopBar', 'NavLink']" note="The design book link is the current one.">
      <div class="[&_header]:static"><TopBar :links="SAMPLE_NAV" :current="SAMPLE_NAV_CURRENT" /></div>
    </PartSample>
    <PartSample title="Toolbar" :parts="['Toolbar', 'ToolRow', 'Tool', 'TextFilter']">
      <Toolbar>
        <ToolRow v-for="row in SAMPLE_TOOL_ROWS" :key="row.label" :label="row.label">
          <Tool v-for="tool in row.tools" :key="tool.text" :text="tool.text" :to="tool.to" :active="tool.active" :count="tool.count" />
        </ToolRow>
        <ToolRow label="Words"><TextFilter text="export" placeholder="Words in the title" /></ToolRow>
      </Toolbar>
    </PartSample>
    <PartSample title="Cards" :parts="['Card']" note="One shape for every object: kind and id, title, one context line, status and labels, one foot line.">
      <div :class="CARDS_LOOK"><Card v-for="card in SAMPLE_CARDS" :key="card.id" :card="card" /></div>
    </PartSample>
    <PartSample title="Hover card" :parts="['RecordLink', 'HoverCard']" note="A record id that opens a card when pointed at or focused (here a plain link: the book reads nothing), then the card for a record, for an acceptance item, while it reads, for an id the memory does not hold, for a read that failed, and for a description longer than the card holds, which scrolls inside it.">
      <RecordLink :target="SAMPLE_LINK_TARGET" mono>{{ SAMPLE_LINK_TARGET.id }}</RecordLink>
      <div class="mt-3 flex flex-wrap items-start gap-3.5"><HoverCard v-for="(glance, position) in SAMPLE_GLANCES" :key="position" :glance="glance" /></div>
    </PartSample>
    <PartSample title="Table" :parts="['DataTable', 'SortHeader', 'ListCell']" note="Every kind of cell a list draws, with a heading sorted each way and one that does not sort.">
      <DataTable>
        <template #head>
          <SortHeader v-for="(kind, position) in cellKinds" :key="kind" :text="CELL_HEADINGS[kind]" :to="sortAddress(kind, position)" :direction="SAMPLE_SORTS[position] ?? ''" />
        </template>
        <tr v-for="row in SAMPLE_ROWS" :key="row.id"><ListCell v-for="kind in cellKinds" :key="kind" :cell="kind" :row="row" /></tr>
      </DataTable>
    </PartSample>
    <PartSample title="Record text" :parts="['Sections', 'Facts', 'Box', 'Note']">
      <Sections :sections="SAMPLE_SECTIONS"><template #body="{ section }">{{ section.text }}</template></Sections>
      <div class="mt-4">
        <Facts :rows="SAMPLE_FACTS">
          <template #value="{ row }">
            <Pill v-if="row.look === 'pill'" :status="row.value" />
            <TextLink v-else-if="row.look === 'link'" :to="row.to" mono>{{ row.value }}</TextLink>
            <template v-else>{{ row.value }}</template>
          </template>
        </Facts>
      </div>
      <Box><template #label>The team recommends</template>Retry a failed export once, then email its creator.</Box>
      <Note>Nothing waits for the owner in this module.</Note>
    </PartSample>
    <PartSample title="Page frame" :parts="['Page', 'Foot', 'ScreenProblem']" note="A page with its headings, the foot line, and what a screen says when its read fails.">
      <div class="rounded-xl border border-dashed border-line">
        <Page><h1>A page title</h1><h2>A section heading</h2></Page>
        <Foot>Read-only view of team-memory, read at 2026-01-10 09:00:00.</Foot>
      </div>
      <ScreenProblem v-for="(problem, kind) in SAMPLE_PROBLEMS" :key="kind" :problem="problem" />
    </PartSample>
    <PartSample title="Owner access line" :parts="['OwnerAccess']" note="Its four states, then the unlocked line with a refused Lock. Nothing here listens to Lock.">
      <OwnerAccess v-for="(line, state) in SAMPLE_OWNER_LINES" :key="state" v-bind="line" />
      <OwnerAccess v-bind="SAMPLE_OWNER_LINES.unlocked" :refusal="SAMPLE_LOCK_REFUSAL" />
    </PartSample>
  </Page>
</template>
