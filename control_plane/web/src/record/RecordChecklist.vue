<script setup lang="ts">
// A task's checklist as the server works it out by harness complete's rule: each item's state and deciding evidence, its other runs folded shut.
// Every item on it is approved but a proposed one, which has no state yet; where the owner may write, each click here is written at once.
import { useMutation, useQueryClient } from '@tanstack/vue-query';
import { computed, ref } from 'vue';
import { formFits, postChange, type ChecklistClick } from '../api/owner';
import { recordPageResource, WAITING_KEY, type RecordReply } from '../api/resources';
import DataTable from '../components/DataTable.vue';
import { FOCUS_LOOK, HEADING_COUNT_LOOK, MONO_LOOK, ROW_LOOK } from '../components/looks';
import Pill from '../components/Pill.vue';
import RecordLink from '../components/RecordLink.vue';
import SortHeader from '../components/SortHeader.vue';
import { saysLoginGone, useOwnerSession } from '../composables/useOwnerSession';
import { PRIMARY_BUTTON_LOOK, QUIET_BUTTON_LOOK } from '../owner/ownerLooks';
import { checklistLine, TOO_LONG_LINE, writeOutcome } from '../owner/ownerSentences';
import type { PrLinking } from './recordParts';
import RecordText from './RecordText.vue';

const props = defineProps<{ reply: RecordReply; linking: PrLinking }>();
const COLUMNS = ['State', 'Item', 'Approval', 'Evidence'] as const;
const HEADING = 'Checklist';
const OLDER = 'older';
const NO_EVIDENCE = '—';
const REVISION_LOOK = `${MONO_LOOK} wrap-anywhere`;
const SUMMARY_LOOK = 'cursor-pointer text-[13px] text-muted';
const ADD_LABEL = 'Add an item: one line';
const ADD_FIELD_LOOK = `min-w-0 flex-1 rounded-full border border-line bg-card px-3 py-[5px] text-[13px] text-ink read-only:opacity-50 ${FOCUS_LOOK}`;
const WHITE_SPACE_RUN = /[\s\p{Cc}]+/gu;  // a pasted control character counts as white space too
const queryClient = useQueryClient();
const { session, canWrite, ownerOrigin, noteRefusal } = useOwnerSession();
const rows = computed(() => props.reply.checklist ?? []);
const editable = computed(() => canWrite.value && !['done', 'retired'].includes(props.reply.status ?? ''));
const feature = computed(() => ({ module: props.reply.module, feature_id: props.reply.id }));
const typed = ref('');
const newItem = computed(() => ({ kind: 'add', ...feature.value, text: typed.value.replace(WHITE_SPACE_RUN, ' ').trim() }) as const);
const tooLong = computed(() => editable.value && !formFits({ ...newItem.value, csrf: session.value?.csrf ?? '' }, newItem.value.text));
// No mutation key: useStatusMoves reads every running change under its own key as a status move.
const { mutate: send, isPending: sending, data: outcome, variables: sent } = useMutation({
  mutationFn: (click: ChecklistClick) => postChange(click, session.value?.csrf ?? ''),
  onSuccess: (reply, click) => {
    if (!reply.ok) noteRefusal(reply.problem);
    else if (click.kind === 'add' && reply.value.status === 'written') typed.value = '';
  },
  onSettled: (_reply, _error, click) => {
    void queryClient.invalidateQueries({ queryKey: WAITING_KEY });  // the top bar's count; the line and the buttons wait for the list alone
    return queryClient.invalidateQueries({ queryKey: recordPageResource('tasks', click.feature_id).key });
  },
});
// The refusal asks to unlock, which is no longer needed once the login is back.
const loginRenewed = computed(() => canWrite.value && outcome.value?.ok === false && saysLoginGone(outcome.value.problem));
// A written Add speaks of the item that left the field: over a second one it would read as that item's.
const writtenUnderNewItem = computed(() => typed.value !== '' && sent.value?.kind === 'add' && outcome.value !== undefined && writeOutcome(outcome.value) === 'written');
const line = computed(() => {
  if (!sent.value || !outcome.value || writtenUnderNewItem.value) return '';
  return loginRenewed.value ? 'Nothing was written. Your login is live again: try again.' : checklistLine(sent.value, outcome.value, ownerOrigin);
});
</script>

<template>
  <template v-if="rows.length || editable || typed">
    <h2>{{ HEADING }}<span :class="HEADING_COUNT_LOOK">{{ rows.length }}</span></h2>
    <DataTable v-if="rows.length">
      <template #head><SortHeader v-for="column in COLUMNS" :key="column" :text="column" /></template>
      <tr v-for="item in rows" :key="item.id">
        <td><Pill v-if="item.state !== null" :status="item.state" /><template v-else>{{ NO_EVIDENCE }}</template></td>
        <td>
          <RecordText :text="item.text" :named="reply" :linking="linking" />
          <details v-if="item.older.length">
            <summary :class="SUMMARY_LOOK">{{ item.older.length }} {{ OLDER }}</summary>
            <ul>
              <li v-for="run in item.older" :key="run.id" :class="ROW_LOOK">
                <RecordLink :target="run" mono>{{ run.id }}</RecordLink> <span :class="REVISION_LOOK">{{ run.artifact_rev }}</span> <Pill :status="run.result ?? ''" />
              </li>
            </ul>
          </details>
        </td>
        <td>
          <div :class="ROW_LOOK">
            <Pill :status="item.state === null ? 'waiting for you' : 'approved'" />
            <div v-if="editable" class="flex gap-2">
              <button v-if="item.state === null" type="button" :class="PRIMARY_BUTTON_LOOK" :disabled="sending" :aria-label="`Approve ${item.id}`"
                @click="send({ kind: 'approve', ...feature, item_id: item.id, tag: item.tag })">Approve</button>
              <button type="button" :class="`${QUIET_BUTTON_LOOK} disabled:opacity-35`" :disabled="sending" :aria-label="`Reject ${item.id}`"
                @click="send({ kind: 'reject', ...feature, item_id: item.id, tag: item.tag })">Reject</button>
            </div>
          </div>
        </td>
        <td>
          <span v-if="item.deciding" :class="ROW_LOOK"><RecordLink :target="item.deciding" mono>{{ item.deciding.id }}</RecordLink> <span :class="REVISION_LOOK">{{ item.deciding.artifact_rev }}</span></span>
          <template v-else>{{ NO_EVIDENCE }}</template>
        </td>
      </tr>
    </DataTable>
    <form v-if="editable || typed" class="mt-3 flex flex-wrap items-center gap-2" @submit.prevent="send(newItem)">
      <input v-model="typed" name="item" :placeholder="ADD_LABEL" :aria-label="ADD_LABEL" :readonly="sending" :class="ADD_FIELD_LOOK" />
      <button type="submit" :class="PRIMARY_BUTTON_LOOK" :disabled="!editable || sending || !newItem.text || tooLong">Add</button>
    </form>
  </template>
  <p aria-live="polite" class="m-0 mt-2 text-[13px] text-ink">{{ [tooLong ? TOO_LONG_LINE : '', line].filter(Boolean).join(' ') }}</p>
</template>
