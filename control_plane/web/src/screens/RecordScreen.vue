<script setup lang="ts">
// One record at its kind's own address. Asked under another kind's collection, the address becomes the record's own, but only
// once the record shown is the one asked: the screen is reused from record to record, and the last record stays while the next loads.
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { recordResource, settingsResource, type RecordCollection } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, ROW_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import Tool from '../components/Tool.vue';
import Toolbar from '../components/Toolbar.vue';
import ToolRow from '../components/ToolRow.vue';
import { useResource } from '../composables/useResource';
import { retiredRow } from '../lists/facets';
import { addressOf, hrefOf, readChosen, RETIRED_FIELD, type AddressSpec } from '../lists/listAddress';
import { isRetired } from '../lists/recordGroups';
import { WAITING_PATH } from '../paths';
import { replacementPath } from '../record/addressFix';
import RecordPanel from '../record/RecordPanel.vue';
import { NO_PR_LINKS, type PrLinking } from '../record/recordParts';
import NotFoundScreen from './NotFoundScreen.vue';

const props = defineProps<{ collection: RecordCollection; id: string }>();
const router = useRouter();
const RETIRED_ADDRESS = { retired: RETIRED_FIELD } as const satisfies AddressSpec;
const route = useRoute();
const { value: reply, problem } = useResource(() => recordResource(props.collection, props.id));
const showRetired = computed(() => readChosen(route.query, RETIRED_ADDRESS).retired);
const retiredLinked = computed(() => reply.value?.related.filter(isRetired).length ?? 0);
// Offered only when a linked list holds a retired record; the browser filters the reply it already has, so the switch costs no read.
const toolbar = computed(() => (retiredLinked.value === 0 ? [] : [retiredRow(showRetired.value,
  hrefOf(route.path, addressOf({ retired: !showRetired.value }, RETIRED_ADDRESS)), retiredLinked.value)]));
const { value: settings } = useResource(settingsResource);
const BACK_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
const linking = computed<PrLinking>(() => (settings.value
  ? { prUrlBase: settings.value.pr_url_base, prRepoName: settings.value.pr_repo_name }
  : NO_PR_LINKS));
const replacement = computed(() => replacementPath(reply.value, props));
const notFound = computed(() => problem.value?.kind === 'not-found');

// replace, not push: the address of the wrong kind leaves no history entry.
watch(replacement, (path) => {
  if (path !== null) void router.replace(path);
}, { immediate: true });
</script>

<template>
  <NotFoundScreen v-if="notFound" />
  <template v-else>
    <ScreenProblem :problem="problem" />
    <Page v-if="reply && replacement === null">
      <div :class="ROW_LOOK"><TextLink :to="WAITING_PATH" :look="BACK_LOOK">← Waiting for you</TextLink></div>
      <Toolbar v-if="toolbar.length > 0">
        <ToolRow v-for="row in toolbar" :key="row.label" :label="row.label">
          <Tool v-for="(chip, position) in row.chips" :key="position" :text="chip.text" :to="chip.href" :active="chip.active" :count="chip.count" />
        </ToolRow>
      </Toolbar>
      <RecordPanel :reply="reply" :linking="linking" :show-retired="showRetired" />
    </Page>
  </template>
</template>
