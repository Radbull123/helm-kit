<script setup lang="ts">
// The record an owner reply binds to, drawn as its own screen draws it, under the reply.
import type { ReplyTargetReply } from '../api/owner';
import { recordResource } from '../api/resources';
import { useResource } from '../composables/useResource';
import { RECORD_COLLECTIONS } from '../paths';
import RecordPanel from '../record/RecordPanel.vue';
import type { PrLinking } from '../record/recordParts';

const props = defineProps<{ target: ReplyTargetReply }>();
const NO_PR_LINKS: PrLinking = { prUrlBase: null, prRepoName: '' };  // a reply needs the record's text, not links to its PRs
const { value: record } = useResource(() => recordResource(RECORD_COLLECTIONS[props.target.bound_kind], props.target.bound_id));
</script>

<template>
  <RecordPanel v-if="record" :reply="record" :linking="NO_PR_LINKS" />
</template>
