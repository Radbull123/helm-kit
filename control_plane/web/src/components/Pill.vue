<script setup lang="ts">
// A status always looks the same: on the board, in tables, on a record and in the inbox (stylesheet.py:46-55).
import { computed } from 'vue';

const props = defineProps<{ status: string }>();
const PILL_BASE = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-md py-0.5 pr-[9px] pl-[7px] text-[11px] font-bold uppercase leading-[18px] tracking-[.04em] '
  + 'before:size-[9px] before:flex-none before:rounded-full before:border-2 before:border-current';
const PILL_DEFAULT_LOOK = 'bg-raised text-ink';
const PILL_LOOKS: Readonly<Record<string, string>> = {
  pending: 'bg-raised text-ink before:border-dashed',
  open: 'bg-raised text-ink before:border-dashed',
  in_progress: 'bg-s-blue text-on-solid',
  blocked: 'bg-s-red text-on-solid',
  failed: 'bg-s-red text-on-solid',
  fail: 'bg-s-red text-on-solid',
  done: 'bg-t-green text-s-green before:bg-current',
  active: 'bg-t-green text-s-green before:bg-current',
  answered: 'bg-t-green text-s-green before:bg-current',
  pass: 'bg-t-green text-s-green',
  succeeded: 'bg-t-green text-s-green',
  closed: 'bg-t-green text-s-green',
  'pending-review': 'bg-s-purple text-on-solid',
  partial: 'bg-t-amber text-s-amber',
  requested: 'bg-t-amber text-s-amber',
  superseded: 'bg-raised text-faint line-through',
  revoked: 'bg-raised text-faint line-through',
  retired: 'bg-raised text-faint line-through',
};
const look = computed(() => PILL_LOOKS[props.status] ?? PILL_DEFAULT_LOOK);
const text = computed(() => props.status.replaceAll('_', ' ').replaceAll('-', ' ') || 'no status');
</script>

<template>
  <span :class="[PILL_BASE, look]">{{ text }}</span>
</template>
