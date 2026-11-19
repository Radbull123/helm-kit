<script setup lang="ts">
// The owner's queue beside the opened item's record: filters in the URL on the left, the record with its answer block on the right.
import { computed } from 'vue';
import { waitingView } from '../api/views';
import OwnerAccess from '../blocks/OwnerAccess.vue';
import RecordPanel from '../blocks/RecordPanel.vue';
import FilterBar from '../components/FilterBar.vue';
import { BTN_BASE, BTN_LOOKS, BTN_SHAPE, HEADING_COUNT_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import Pri from '../components/Pri.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useListQuery } from '../composables/useListQuery';
import { useView } from '../composables/useView';
import { NOTHING_WAITING_LINE } from '../ownerSentences';
import { recordPath } from '../paths';
import { waitingGroups } from './waitingChips';
import { rowMeta } from './waitingRows';

const { query, linkTo } = useListQuery('waiting');
const { view, meta, error, dataUpdatedAt } = useView(() => waitingView(query.value));
// "waited" counts from the browser's date at the last load. The view object stays the same when a load brings equal data, so the load time is what moves it.
const today = computed(() => new Date(dataUpdatedAt.value));
const groups = computed(() => (view.value ? waitingGroups(view.value, linkTo) : []));

const QUEUE_ROW_LOOK = 'grid grid-cols-[28px_minmax(0,1fr)] gap-x-2.5 gap-y-0.5 border-b border-line border-l-2 py-2.5 pr-4 pl-3.5 text-inherit no-underline '
  + 'hover:bg-hover hover:no-underline scroll-mt-[90px]';
const IDLE_ROW_LOOK = `${QUEUE_ROW_LOOK} border-l-transparent`;
const OPENED_ROW_LOOK = `${QUEUE_ROW_LOOK} bg-accent-bg border-l-accent`;
const STEP_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
// The list step has no `inline-block` of its own: BTN_BASE's would win over `hidden` on wide screens.
const LIST_STEP_LOOK = `${BTN_SHAPE} ${BTN_LOOKS.quiet} hidden max-wide:inline-block`;

// Nothing asked for: the first item is the open one.
const opened = computed(() => {
  const shown = view.value;
  const position = shown ? shown.items.findIndex((item) => item.id === shown.open_id) : -1;
  return position < 0 ? 0 : position;
});
const openedItem = computed(() => view.value?.items[opened.value]);
const previousId = computed(() => (view.value?.open_id ? view.value.previous_id ?? '' : ''));
const nextId = computed(() => (view.value?.open_id ? view.value.next_id ?? '' : view.value?.items[1]?.id ?? ''));

function openLink(id: string): string {
  return `${linkTo({ open: id })}#r-${id}`;
}
</script>

<template>
  <ScreenProblem :error="error" />
  <div v-if="view" class="grid h-[calc(100vh-46px)] grid-cols-[minmax(330px,410px)_minmax(0,1fr)] max-wide:block max-wide:h-auto">
    <div :class="['flex min-h-0 flex-col border-r border-line max-wide:border-r-0', view.open_id ? 'max-wide:hidden' : '']">
      <div class="flex flex-col gap-2 border-b border-line px-4 pt-3.5 pb-3">
        <h1 class="m-0 text-[16px] font-[650] text-strong">Waiting for you<span :class="HEADING_COUNT_LOOK">{{ view.items.length }}</span></h1>
        <OwnerAccess />
        <FilterBar :groups="groups" />
      </div>
      <div v-if="view.items.length === 0" class="px-4 py-3.5"><Note>{{ NOTHING_WAITING_LINE }}</Note></div>
      <div v-else class="min-h-0 flex-1 overflow-auto max-wide:overflow-visible">
        <TextLink v-for="(item, position) in view.items" :id="`r-${item.id}`" :key="item.id" :to="openLink(item.id)"
          :look="position === opened ? OPENED_ROW_LOOK : IDLE_ROW_LOOK">
          <Pri :priority="typeof item.priority === 'string' ? item.priority : null" />
          <span class="truncate text-[14px] text-strong">{{ item.title }}</span>
          <span class="col-start-2 truncate text-[12px] text-muted">{{ rowMeta(item, today) }}</span>
        </TextLink>
      </div>
    </div>
    <div :class="['min-h-0 overflow-auto', view.open_id ? '' : 'max-wide:hidden']">
      <section v-if="openedItem" class="mx-auto max-w-[880px] px-8 pt-3.5 pb-16 max-wide:px-4 max-wide:pt-3 max-wide:pb-10">
        <div class="mb-[18px] flex flex-wrap items-center gap-1 text-[12.5px] text-muted [&>*]:whitespace-nowrap">
          <TextLink :to="linkTo({ open: '' })" :look="LIST_STEP_LOOK">← List</TextLink>
          <TextLink v-if="previousId" :to="openLink(previousId)" :look="STEP_LOOK" accesskey="p">↑ Previous</TextLink>
          <span v-else :class="STEP_LOOK" aria-disabled="true">↑ Previous</span>
          <TextLink v-if="nextId" :to="openLink(nextId)" :look="STEP_LOOK" accesskey="n">↓ Next</TextLink>
          <span v-else :class="STEP_LOOK" aria-disabled="true">↓ Next</span>
          <span class="mx-2">{{ opened + 1 }} of {{ view.items.length }}</span>
          <TextLink :to="recordPath(openedItem)" mono class="ml-auto">{{ openedItem.id }} ↗</TextLink>
        </div>
        <RecordPanel v-if="view.open_record" :view="view.open_record" :pr-url-base="meta?.pr_url_base ?? null" narrow />
      </section>
    </div>
  </div>
</template>
