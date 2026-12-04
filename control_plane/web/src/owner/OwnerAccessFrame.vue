<script setup lang="ts">
// Reads the owner's access and login and performs Lock, so the access line it draws takes props only and the design book can draw it.
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { lock } from '../api/owner';
import OwnerAccess from '../components/OwnerAccess.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { UNLOCK_ENDED_QUERY, UNLOCK_PATH } from '../paths';
import type { OwnerLineSession } from './ownerLine';
import { loginRefusalSentence } from './ownerSentences';

const router = useRouter();
const { access, session, onOwnerHost, ownerOrigin, adopt, noteRefusal } = useOwnerSession();
const unlockAddress = `${ownerOrigin}${UNLOCK_PATH}`;
const refusal = ref<string>();
const locking = ref(false);
// The csrf stays here: the line gets the state and the end time, and nothing while no reply is read.
const lineSession = computed<OwnerLineSession | undefined>(() => (session.value ? { state: session.value.state, ends_at: session.value.ends_at } : undefined));

// The Unlock screen reads the ended query and says the login ended; a refusal stays on this line.
async function lockNow(): Promise<void> {
  const csrf = session.value?.csrf;
  if (locking.value || !csrf) return;
  locking.value = true;
  const result = await lock(csrf);
  locking.value = false;
  if (!result.ok) {
    refusal.value = loginRefusalSentence(result.problem, ownerOrigin);
    noteRefusal(result.problem);
    return;
  }
  refusal.value = undefined;
  adopt(result.value);
  await router.push({ path: UNLOCK_PATH, query: { [UNLOCK_ENDED_QUERY]: null } });
}
</script>

<template>
  <OwnerAccess v-if="access" :access="access" :session="lineSession" :on-owner-host="onOwnerHost" :unlock-address="unlockAddress"
    :locking="locking" :refusal="refusal" @lock="lockNow" />
</template>
