<script setup lang="ts">
// Where the owner types the code `harness web unlock` printed: on the owner host only, since the login's cookie lives there.
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { unlock } from '../api/owner';
import Box from '../components/Box.vue';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { readTime } from '../frame';
import { CODE_FIELD_LOOK, OWNER_LINK_LOOK, PRIMARY_BUTTON_LOOK } from '../owner/ownerLooks';
import { CODE_EXAMPLE, loginRefusalSentence, readOnlyLine } from '../owner/ownerSentences';
import { UNLOCK_ENDED_QUERY, UNLOCK_PATH, WAITING_PATH } from '../paths';

const CODE_MAX_LENGTH = 24;  // the old page's limit: a code's 16 characters, with room for dashes and spaces
const route = useRoute();
const { access, session, problem, onOwnerHost, ownerOrigin, adopt } = useOwnerSession();
const unlockAddress = `${ownerOrigin}${UNLOCK_PATH}`;
const code = ref('');
const refusal = ref<string>();
const sending = ref(false);
const ended = computed(() => UNLOCK_ENDED_QUERY in route.query);

async function submit(): Promise<void> {
  if (sending.value) return;
  sending.value = true;
  refusal.value = undefined;
  const result = await unlock(code.value);
  sending.value = false;
  if (!result.ok) {
    refusal.value = loginRefusalSentence(result.problem, ownerOrigin);
    return;
  }
  code.value = '';
  adopt(result.value);
}
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <h1>Unlock</h1>
    <Note v-if="access?.writes === 'off'">{{ readOnlyLine(access.env_file) }}</Note>
    <Box v-else-if="access && !onOwnerHost">
      <template #label>Owner host</template>
      Type the code on the owner host: <a :href="unlockAddress" :class="OWNER_LINK_LOOK">{{ unlockAddress }}</a>.
    </Box>
    <Box v-else-if="session?.state === 'unlocked' && session.ends_at">
      <template #label>Unlocked</template>
      You are logged in as the owner until {{ readTime(session.ends_at) }}. <TextLink :to="WAITING_PATH">Go to Waiting for you</TextLink>.
    </Box>
    <Box v-else-if="session">
      <template #label>Owner login</template>
      <p v-if="ended" class="m-0 mb-2">The owner login has ended.</p>
      <p class="m-0">Run <code>harness web unlock</code> in your terminal and type the code here. It works once, for 5 minutes.</p>
      <form class="mt-3 flex flex-wrap items-center gap-2" @submit.prevent="submit">
        <label>Code<input v-model="code" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false"
          :maxlength="CODE_MAX_LENGTH" :placeholder="CODE_EXAMPLE" required :class="CODE_FIELD_LOOK" /></label>
        <button type="submit" :class="PRIMARY_BUTTON_LOOK" :disabled="sending">Unlock</button>
      </form>
      <p v-if="refusal" role="alert" class="m-0 mt-2 text-ink">{{ refusal }}</p>
    </Box>
  </Page>
</template>
