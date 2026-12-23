<script setup lang="ts">
// The digest days: a list beside the day on a wide window and one select on a narrow one, both drawn from the same items.
import { useRouter } from 'vue-router';
import type { DigestListed } from '../api/resources';
import { FOCUS_LOOK } from '../components/looks';
import TextLink from '../components/TextLink.vue';
import { digestDayPath } from '../paths';

defineProps<{ days: readonly DigestListed[]; current: string | undefined }>();
const router = useRouter();
const PICKER_LABEL = 'Digests';
const DAY_BASE = 'mb-1 block rounded-lg px-3 py-2 text-[13px] no-underline hover:no-underline';
const DAY_LOOK = `${DAY_BASE} hover:bg-hover`;
const PICKED_DAY_LOOK = `${DAY_BASE} bg-accent-bg`;
const SELECT_LOOK = `mb-3 w-full rounded-lg border border-line bg-card px-3 py-2 text-[13px] text-ink wide:hidden ${FOCUS_LOOK}`;

function noteOf(waits: number): string {
  return waits > 0 ? `${waits} waits for you` : 'all settled';
}

function openChosen(event: Event): void {
  void router.push(digestDayPath((event.target as HTMLSelectElement).value));
}
</script>

<template>
  <div>
    <nav :aria-label="PICKER_LABEL" class="max-wide:hidden">
      <!-- aria-current is set here: at /digest the router matches no day's own address, yet the newest one is shown. -->
      <TextLink v-for="item in days" :key="item.day" :to="digestDayPath(item.day)" :look="item.day === current ? PICKED_DAY_LOOK : DAY_LOOK"
        :aria-current="item.day === current ? 'page' : undefined">
        <span class="block font-semibold text-strong">{{ item.label }}</span>
        <span class="block text-[12px]" :class="item.waits > 0 ? 'text-s-amber' : 'text-muted'">{{ noteOf(item.waits) }}</span>
      </TextLink>
    </nav>
    <select v-if="days.length > 0" :aria-label="PICKER_LABEL" :value="current" :class="SELECT_LOOK" @change="openChosen">
      <option v-if="!days.some((item) => item.day === current)" :value="current" disabled>Pick a day</option>
      <option v-for="item in days" :key="item.day" :value="item.day">{{ item.label }} · {{ noteOf(item.waits) }}</option>
    </select>
  </div>
</template>
