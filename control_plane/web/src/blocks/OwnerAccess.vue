<script setup lang="ts">
// The owner's state at the head of Waiting for you: read-only and why, or unlocked until when, with Lock.
import { ref } from 'vue';
import { lock } from '../api/owner';
import { problemSentence } from '../api/problems';
import Btn from '../components/Btn.vue';
import { MONO_LOOK } from '../components/looks';
import TextLink from '../components/TextLink.vue';
import { useOwnerSession } from '../composables/useOwnerSession';
import { readOnlyLine } from '../ownerSentences';

const { session, adopt } = useOwnerSession();
const problem = ref<string>();

async function lockNow(csrf: string): Promise<void> {
  const result = await lock(csrf);
  if (result.ok) adopt(result.envelope);
  problem.value = result.ok ? undefined : problemSentence(result.error);
}
</script>

<template>
  <div v-if="session" class="text-[12px] text-muted">
    <template v-if="session.state === 'off'">{{ readOnlyLine(session.env_file) }}</template>
    <template v-else-if="session.state === 'locked'">
      Read-only. Run <code :class="MONO_LOOK">harness web unlock</code> in your terminal, then type the code at
      <TextLink :to="session.unlock_url">{{ session.unlock_url }}</TextLink>.
    </template>
    <div v-else class="flex items-center gap-1.5">
      <span class="inline-block size-2 rounded-full bg-s-green"></span>
      Unlocked as the owner until {{ session.ends_at }} (or Lock, or a server restart).
      <Btn look="quiet" type="button" @click="lockNow(session.csrf)">Lock</Btn>
    </div>
    <p v-if="problem" class="m-0">{{ problem }}</p>
  </div>
</template>
