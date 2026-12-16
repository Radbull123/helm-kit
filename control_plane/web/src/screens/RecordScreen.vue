<script setup lang="ts">
// One record at its kind's own address. The screen is reused from record to record and keeps the last record while the next loads,
// so a wrong kind's address becomes the record's own, and the reply form appears, only once the record shown is the one asked.
import { computed, watch } from 'vue';
import { useRouter } from 'vue-router';
import { recordPageResource, settingsResource, waitingResource, type RecordCollection } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, ROW_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useResource } from '../composables/useResource';
import OwnerReply from '../owner/OwnerReply.vue';
import { ownerDecides } from '../owner/replyOffer';
import { WAITING_PATH } from '../paths';
import { replacementPath } from '../record/addressFix';
import RecordPanel from '../record/RecordPanel.vue';
import { NO_PR_LINKS, type PrLinking } from '../record/recordParts';
import NotFoundScreen from './NotFoundScreen.vue';

const props = defineProps<{ collection: RecordCollection; id: string }>();
const router = useRouter();
const { value: reply, problem } = useResource(() => recordPageResource(props.collection, props.id));
const { value: settings } = useResource(settingsResource);
// The frame's own waiting read, so asking whether the owner decides on this record costs no request.
const { value: waiting } = useResource(() => waitingResource({}));
const decidable = computed(() => reply.value !== undefined && ownerDecides(reply.value, waiting.value?.items ?? []));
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
      <RecordPanel :reply="reply" :linking="linking">
        <OwnerReply v-if="reply.id === id" :key="reply.id" :id="reply.id" :decidable="decidable" />
      </RecordPanel>
    </Page>
  </template>
</template>
