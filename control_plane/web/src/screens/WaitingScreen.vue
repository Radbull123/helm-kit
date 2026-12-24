<script setup lang="ts">
// Waiting for you: what waits and why comes from the API; rows, chips and the opened item are built here. The address is the
// screen's state, save one: the item the owner typed in or sent from stays open, whatever the list then holds, until they open another
// or, with nothing left to send in it, change the address.
import { computed, ref, shallowRef, watch } from 'vue';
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
import { countable, useResource } from '../composables/useResource';
import { offeredModule } from '../lists/facets';
import { readChosen } from '../lists/listAddress';
import { priorityOf } from '../record/recordFacts';
import { shownTitle } from '../record/recordTitle';
import { REASON_LABELS } from '../waiting/reasonLabels';
import WaitingPane from '../waiting/WaitingPane.vue';
import { chipsOf, isNamedRow, shownSteps, requestsOf, WAITING_ADDRESS, WAITING_FACETS, waited, waitingHref, type WaitingChosen } from '../waiting/waitingView';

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
// Every waiting record: the same key as the type chips' read and the top bar's count, so it is asked once.
const { value: every } = useResource(() => waitingResource({}));
// A module no waiting record has is never sent: it is held back until the list says, then dropped from the address.
const sentModule = computed(() => offeredModule(chosen.value.module, [], every.value?.items.map((entry) => entry.record)));
const asked = computed<WaitingChosen>(() => ({ ...chosen.value, module: sentModule.value ?? '' }));
const { rows, facets, problem } = useCountedList(waitingResource, WAITING_FACETS, () => requestsOf(asked.value));
const shown = computed(() => rows.value ?? []);
const isCounted = computed(() => countable({ value: rows, problem }) !== undefined);
// Chip hrefs come from the address, not from what is asked: while the every-read loads, asked.module is '' and a chip clicked then would drop the module.
const toolbar = computed(() => chipsOf(chosen.value, facets.value));
const kept = shallowRef<WaitingEntry | null>(null);
// The server puts what cannot be told last; it stands apart, under a heading of its own.
const waits = computed(() => shown.value.filter((entry) => entry.reason !== 'unreadable'));
const unreadable = computed(() => shown.value.filter((entry) => entry.reason === 'unreadable'));
const unread = computed(() => every.value?.unread ?? []);  // files no record stands for: no filter can say anything of them
const unreadCount = computed(() => unreadable.value.length + unread.value.length);
const steps = computed(() => shownSteps(shown.value, chosen.value.open, kept.value));
const isKeptNamed = computed(() => kept.value !== null && isNamedRow([kept.value], chosen.value.open));
// A narrow window shows the pane for an item the address names, and for one kept at the address it was sent from, though the list dropped it.
const isKeptInSight = ref(false);
const isKeptSettled = ref(false);
const isOpen = computed(() => isNamedRow(shown.value, chosen.value.open) || isKeptNamed.value || (isKeptInSight.value && steps.value?.shown === kept.value));

// The address the screen itself moves to: not the owner's change, so it lets nothing go.
let ownAddress: string | null = null;
// replace, not push: the address loses a module no waiting record has, as the old page ignored it, with no history entry.
watch(sentModule, (checked) => {
  if (checked !== '' || chosen.value.module === '') return;
  const href = waitingHref(chosen.value, { module: '', open: chosen.value.open });
  ownAddress = router.resolve(href).fullPath;
  void router.replace(href);
}, { immediate: true });
// The opened row is brought into view, as the old page's #r-<id> fragment did.
watch(() => chosen.value.open, (open) => {
  if (open !== '') document.getElementById(`${ROW_ID_PREFIX}${open}`)?.scrollIntoView({ block: 'nearest' });
}, { flush: 'post' });
// Another item's address lets the kept one go; one that names no item, as a chip's, does so only when no words in it wait to be sent.
watch(() => route.fullPath, (address) => {
  const isOwnMove = address === ownAddress;
  ownAddress = null;
  if (isOwnMove) return;
  isKeptInSight.value = false;
  if (!isKeptNamed.value && (chosen.value.open !== '' || isKeptSettled.value)) kept.value = null;
});

function keepShown(): void {
  kept.value = steps.value?.shown ?? null;
  isKeptInSight.value = true;
  isKeptSettled.value = false;
}

function metaOf(entry: WaitingEntry): string {
  return [entry.record.id, REASON_LABELS[entry.reason], waited(entry.waits_since, new Date()),
    entry.turn.problem !== null && entry.reason !== 'unreadable' ? 'not certain' : ''].filter((part) => part !== '').join(META_SEPARATOR);
}
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <div class="grid grid-cols-[minmax(330px,410px)_minmax(0,1fr)] items-start gap-8 max-wide:block">
      <div :class="{ 'max-wide:hidden': isOpen }">
        <h1>Waiting for you<span v-if="isCounted" :class="HEADING_COUNT_LOOK">{{ waits.length }}<template v-if="unreadCount"> · {{ unreadCount }} cannot be read</template></span></h1>
        <Toolbar>
          <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
            <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
          </ToolRow>
        </Toolbar>
        <Note v-if="rows !== undefined && shown.length + unread.length === 0">{{ NOTHING_WAITING }}</Note>
        <div v-for="(entries, place) in [waits, unreadable]" :key="place" class="border-t border-line">
          <h2 v-if="place > 0 && unreadCount">{{ REASON_LABELS.unreadable }}</h2>
          <TextLink v-for="entry in entries" :id="`${ROW_ID_PREFIX}${entry.record.id}`" :key="`${entry.reason}/${entry.bound?.id}/${entry.record.id}`"
            :to="waitingHref(chosen, { open: entry.record.id })" :look="entry === steps?.shown ? OPENED_ROW_LOOK : WAITING_ROW_LOOK">
            <Pri :priority="priorityOf(entry.record)" class="mt-px" />
            <span class="truncate text-[14px] text-strong">{{ shownTitle(entry.record) }}</span>
            <span class="col-start-2 truncate text-[12px] text-muted">{{ metaOf(entry) }}</span>
          </TextLink>
          <template v-if="place > 0">
            <p v-for="file in unread" :key="file.name" class="m-0 border-b border-line py-2.5 pr-4 pl-4 text-[12px] text-muted wrap-anywhere"><span class="block text-[14px] text-strong">{{ file.name }}</span>{{ file.problem }}</p>
          </template>
        </div>
      </div>
      <WaitingPane v-if="steps" :class="{ 'max-wide:hidden': !isOpen }" :steps="steps" :chosen="chosen" @sent="keepShown" @settled="isKeptSettled = true" />
    </div>
  </Page>
</template>
