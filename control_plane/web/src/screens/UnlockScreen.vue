<script setup lang="ts">
// Where the owner types the code `harness web unlock` printed: only on the owner host, and the code goes in the POST body alone.
import { computed, ref } from 'vue';
import type { ApiError } from '../api/client';
import { unlock } from '../api/owner';
import { problemSentence } from '../api/problems';
import Btn from '../components/Btn.vue';
import { FIELD_LOOK, FOCUS_LOOK, MONO_LOOK } from '../components/looks';
import Note from '../components/Note.vue';
import OwnBox from '../components/OwnBox.vue';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { CODE_EXAMPLE, readOnlyLine, UNLOCK_SENTENCES } from '../ownerSentences';
import { WAITING_PATH } from '../paths';

const CODE_MAX_LENGTH = 24;
const { session, error, adopt } = useOwnerSession();
const code = ref('');
const refusal = ref<string>();
// The owner's cookie and Origin belong to the owner host; on any other host the form could only be refused.
const onOwnerHost = computed(() => session.value !== undefined && new URL(session.value.unlock_url, window.location.href).origin === window.location.origin);

function refusalSentence(problem: ApiError): string {
  return (problem.kind === 'refused' ? UNLOCK_SENTENCES[problem.reason] : undefined) ?? problemSentence(problem);
}

async function submit(): Promise<void> {
  const result = await unlock(code.value);
  if (result.ok) adopt(result.envelope);
  refusal.value = result.ok ? undefined : refusalSentence(result.error);
}
</script>

<template>
  <ScreenProblem :error="error" />
  <Page v-if="session">
    <template v-if="session.state === 'unlocked'">
      <h1>Unlocked</h1>
      <OwnBox>You are logged in as the owner until {{ session.ends_at }}. <TextLink :to="WAITING_PATH">Go to Waiting for you</TextLink>.</OwnBox>
    </template>
    <template v-else>
      <h1>Unlock</h1>
      <Note v-if="session.state === 'off'">{{ readOnlyLine(session.env_file) }}</Note>
      <OwnBox v-else-if="!onOwnerHost">Type the code on the owner host: <TextLink :to="session.unlock_url">{{ session.unlock_url }}</TextLink>.</OwnBox>
      <OwnBox v-else>
        <p class="mt-0">Run <code :class="MONO_LOOK">harness web unlock</code> in your terminal and type the code here. It works once, for 5 minutes.</p>
        <Note v-if="refusal">{{ refusal }}</Note>
        <form class="mt-3 flex flex-wrap items-center gap-2" @submit.prevent="submit">
          <label>Code <input v-model="code" name="code" :class="[FIELD_LOOK, FOCUS_LOOK]" autocomplete="off" autocapitalize="characters"
                             spellcheck="false" :maxlength="CODE_MAX_LENGTH" :placeholder="CODE_EXAMPLE" required></label>
          <Btn look="primary">Unlock</Btn>
        </form>
      </OwnBox>
    </template>
  </Page>
</template>
