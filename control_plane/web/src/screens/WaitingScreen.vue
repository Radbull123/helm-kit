<script setup lang="ts">
// Waiting for you: what waits for the owner and why comes from the API; the rows, the chips, the opened item and its
// neighbours are built here from its replies, and the address is the screen's only state.
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { waitingResource, type WaitingEntry } from '../api/resources';
import { HEADING_COUNT_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import Pri from '../components/Pri.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useCountedList } from '../composables/useCountedList';
import { useResource } from '../composables/useResource';
import { offeredModule } from '../lists/facets';
import { readChosen } from '../lists/listAddress';
import { isRetired } from '../lists/recordGroups';
import { priorityOf } from '../record/recordFacts';
import { retiredLine } from '../record/recordLabels';
import { shownTitle } from '../record/recordTitle';
import { REASON_LABELS } from '../waiting/reasonLabels';
import WaitingPane from '../waiting/WaitingPane.vue';
import { chipsOf, isNamedRow, openedOf, requestsOf, stepsOf, WAITING_ADDRESS, WAITING_FACETS, waited, waitingHref, type WaitingChosen } from '../waiting/waitingView';

const NOTHING_WAITING = 'Nothing waits on you here.';
const META_SEPARATOR = ' · ';
const ROW_ID_PREFIX = 'r-';
// The old page's rows (`a.row`, `a.row.sel`): a priority badge, then the title, then the meta line under it.
const ROW_BASE = 'grid grid-cols-[28px_minmax(0,1fr)] gap-x-2.5 gap-y-0.5 border-b border-l-2 border-b-line py-2.5 pr-4 pl-3.5 text-ink no-underline hover:no-underline';
const WAITING_ROW_LOOK = `${ROW_BASE} border-l-transparent hover:bg-hover`;
const OPENED_ROW_LOOK = `${ROW_BASE} border-l-accent bg-accent-bg`;
const route = useRoute();
const router = useRouter();
const chosen = computed(() => readChosen(route.query, WAITING_ADDRESS));
// Every waiting record: the same key as the type chips' read and the top bar's count, so it is asked once. With the switch
// off this is `{}`, the top bar's key; with it on, `{ retired: true }`, the type chips' key, so it adds no read.
const { value: every } = useResource(() => waitingResource({ retired: chosen.value.retired || undefined }));
// A module no waiting record has is never sent: it is held back until the list says, then dropped from the address.
const sentModule = computed(() => offeredModule(chosen.value.module, [], every.value?.items.map((entry) => entry.record)));
const asked = computed<WaitingChosen>(() => ({ ...chosen.value, module: sentModule.value ?? '' }));
const { rows, facets, problem } = useCountedList(waitingResource, WAITING_FACETS, () => requestsOf(asked.value));
const shown = computed(() => rows.value ?? []);
// Chip hrefs come from the address, not from what is asked: while the every-read loads, asked.module is '' and a chip clicked then would drop the module.
const toolbar = computed(() => chipsOf(chosen.value, facets.value));
const opened = computed(() => openedOf(shown.value, chosen.value.open));
const steps = computed(() => (opened.value === null ? null : stepsOf(shown.value, opened.value)));
const isOpen = computed(() => isNamedRow(shown.value, chosen.value.open));

// replace, not push: the address loses a module no waiting record has, as the old page ignored it, with no history entry.
watch(sentModule, (checked) => {
  if (checked === '' && chosen.value.module !== '') void router.replace(waitingHref(chosen.value, { module: '', open: chosen.value.open }));
}, { immediate: true });
// The opened row is brought into view, as the old page's #r-<id> fragment did.
watch(() => chosen.value.open, (open) => {
  if (open !== '') document.getElementById(`${ROW_ID_PREFIX}${open}`)?.scrollIntoView({ block: 'nearest' });
}, { flush: 'post' });

function metaOf(entry: WaitingEntry): string {
  const retired = isRetired(entry.record) ? retiredLine(entry.record.fields) : '';
  return [entry.record.id, REASON_LABELS[entry.reason], waited(entry.waits_since, new Date()), retired].filter((part) => part !== '').join(META_SEPARATOR);
}
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <div class="grid grid-cols-[minmax(330px,410px)_minmax(0,1fr)] items-start gap-8 max-wide:block">
      <div :class="{ 'max-wide:hidden': isOpen }">
        <h1>Waiting for you<span :class="HEADING_COUNT_LOOK">{{ shown.length }}</span></h1>
        <Toolbar>
          <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
            <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
          </ToolRow>
        </Toolbar>
        <Note v-if="rows !== undefined && shown.length === 0">{{ NOTHING_WAITING }}</Note>
        <div class="border-t border-line">
          <TextLink v-for="(entry, position) in shown" :id="`${ROW_ID_PREFIX}${entry.record.id}`" :key="`${entry.reason}/${entry.bound.id}/${entry.record.id}`"
            :to="waitingHref(chosen, { open: entry.record.id })" :look="position === opened ? OPENED_ROW_LOOK : WAITING_ROW_LOOK">
            <Pri :priority="priorityOf(entry.record)" class="mt-px" />
            <span class="truncate text-[14px] text-strong">{{ shownTitle(entry.record) }}</span>
            <span class="col-start-2 truncate text-[12px] text-muted">{{ metaOf(entry) }}</span>
          </TextLink>
        </div>
      </div>
      <WaitingPane v-if="steps" :class="{ 'max-wide:hidden': !isOpen }" :steps="steps" :chosen="chosen" />
    </div>
  </Page>
</template>
