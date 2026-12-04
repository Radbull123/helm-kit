<script setup lang="ts">
// The owner's state under the top bar of every screen: read-only and why, where to unlock, or unlocked until when, with Lock.
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { lock } from '../api/owner';
import { useOwnerSession } from '../composables/useOwnerSession';
import { readTime } from '../frame';
import { OWNER_LINK_LOOK, QUIET_BUTTON_LOOK } from '../owner/ownerLooks';
import { loginRefusalSentence, readOnlyLine } from '../owner/ownerSentences';
import { UNLOCK_ENDED_QUERY, UNLOCK_PATH } from '../paths';
import { MONO_LOOK, PAGE_WIDTH_LOOK } from './looks';
import TextLink from './TextLink.vue';

const router = useRouter();
const { access, session, onOwnerHost, ownerOrigin, adopt, noteRefusal } = useOwnerSession();
const unlockAddress = `${ownerOrigin}${UNLOCK_PATH}`;
const refusal = ref<string>();
const locking = ref(false);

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
  <div v-if="access" :class="[PAGE_WIDTH_LOOK, 'pt-2 text-[12px] text-muted']">
    <template v-if="access.writes === 'off'">{{ readOnlyLine(access.env_file) }}</template>
    <template v-else-if="!onOwnerHost">
      Read-only. To act as the owner, open <a :href="unlockAddress" :class="OWNER_LINK_LOOK">{{ unlockAddress }}</a>.
    </template>
    <div v-else-if="session?.state === 'unlocked' && session.ends_at" class="flex items-center gap-1.5">
      <span class="inline-block size-2 rounded-full bg-s-green"></span>
      Unlocked as the owner until {{ readTime(session.ends_at) }} (or Lock, or a server restart).
      <button type="button" :class="QUIET_BUTTON_LOOK" :disabled="locking" @click="lockNow">Lock</button>
    </div>
    <template v-else-if="session">
      Read-only. Run <code :class="MONO_LOOK">harness web unlock</code> in your terminal, then type the code at
      <TextLink :to="UNLOCK_PATH">{{ unlockAddress }}</TextLink>.
    </template>
    <p v-if="refusal" role="alert" class="m-0 text-ink">{{ refusal }}</p>
  </div>
</template>
