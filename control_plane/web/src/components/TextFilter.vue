<script setup lang="ts">
// The words filter of a list: a GET form that carries the list's other filters along (`.field`; the Python text_filter it replaces is gone).
import { computed } from 'vue';
import Btn from './Btn.vue';
import { FIELD_LOOK, FOCUS_LOOK } from './looks';

const props = defineProps<{
  action: string;
  hidden: readonly { readonly name: string; readonly value: string }[];
  text: string;
  placeholder: string;
}>();
const carried = computed(() => props.hidden.filter((field) => field.value !== ''));
</script>

<template>
  <form method="get" :action="action" class="m-0 flex items-center gap-1.5">
    <input v-for="field in carried" :key="field.name" type="hidden" :name="field.name" :value="field.value" />
    <input name="q" :value="text" :placeholder="placeholder" :aria-label="placeholder" :class="[FIELD_LOOK, FOCUS_LOOK]" />
    <Btn>Filter</Btn>
  </form>
</template>
