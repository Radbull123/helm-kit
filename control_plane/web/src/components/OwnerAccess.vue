<script setup lang="ts">
// The owner's state under the top bar, drawn from its props: read-only and why, where to unlock, or unlocked until when, with Lock.
import { readTime } from '../frame';
import type { OwnerLineProps } from '../owner/ownerLine';
import { OWNER_LINK_LOOK, QUIET_BUTTON_LOOK } from '../owner/ownerLooks';
import { readOnlyLine } from '../owner/ownerSentences';
import { UNLOCK_PATH } from '../paths';
import { MONO_LOOK, PAGE_WIDTH_LOOK } from './looks';
import TextLink from './TextLink.vue';

defineProps<OwnerLineProps>();
const emit = defineEmits<{ lock: [] }>();
</script>

<template>
  <div :class="[PAGE_WIDTH_LOOK, 'pt-2 text-[12px] text-muted']">
    <template v-if="access.writes === 'off'">{{ readOnlyLine(access.env_file) }}</template>
    <template v-else-if="!onOwnerHost">
      Read-only. To act as the owner, open <a :href="unlockAddress" :class="OWNER_LINK_LOOK">{{ unlockAddress }}</a>.
    </template>
    <div v-else-if="session?.state === 'unlocked' && session.ends_at" class="flex items-center gap-1.5">
      <span class="inline-block size-2 rounded-full bg-s-green"></span>
      Unlocked as the owner until {{ readTime(session.ends_at) }} (or Lock, or a server restart).
      <button type="button" :class="QUIET_BUTTON_LOOK" :disabled="locking" @click="emit('lock')">Lock</button>
    </div>
    <template v-else-if="session">
      Read-only. Run <code :class="MONO_LOOK">harness web unlock</code> in your terminal, then type the code at
      <TextLink :to="UNLOCK_PATH">{{ unlockAddress }}</TextLink>.
    </template>
    <p v-if="refusal" role="alert" class="m-0 text-ink">{{ refusal }}</p>
  </div>
</template>
