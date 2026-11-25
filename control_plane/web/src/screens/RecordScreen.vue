<script setup lang="ts">
// One record at its kind's own address. Asked under another kind's collection, the address becomes the record's own, but only
// once the record shown is the one asked: the screen is reused from record to record, and the last record stays while the next loads.
import { computed, watch } from 'vue';
import { useRouter } from 'vue-router';
import { recordResource, settingsResource, type RecordCollection } from '../api/resources';
import { BTN_BASE, BTN_LOOKS, ROW_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useResource } from '../composables/useResource';
import { WAITING_PATH } from '../paths';
import { replacementPath } from '../record/addressFix';
import RecordPanel from '../record/RecordPanel.vue';
import type { PrLinking } from '../record/recordParts';
import NotFoundScreen from './NotFoundScreen.vue';

const props = defineProps<{ collection: RecordCollection; id: string }>();
const router = useRouter();
const { value: reply, problem } = useResource(() => recordResource(props.collection, props.id));
const { value: settings } = useResource(settingsResource);
const BACK_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet}`;
const NO_PR_LINKS: PrLinking = { prUrlBase: null, prRepoName: '' };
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
      <RecordPanel :reply="reply" :linking="linking" />
    </Page>
  </template>
</template>
