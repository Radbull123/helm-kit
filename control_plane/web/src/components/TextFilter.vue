<script setup lang="ts">
// A list's words box: the words typed become the address's `q` when Filter is pressed, as the old form's GET did.
import { ref, watch } from 'vue';
import { BTN_BASE, BTN_LOOKS, FIELD_LOOK, FOCUS_LOOK } from './looks';

const props = defineProps<{ text: string; placeholder: string }>();
const emit = defineEmits<{ filter: [text: string] }>();
const typed = ref(props.text);
// Kept level with the address, so the back button shows the words that list was filtered by.
watch(() => props.text, (text) => {
  typed.value = text;
});
const BUTTON_LOOK = `${BTN_BASE} ${BTN_LOOKS.plain}`;
</script>

<template>
  <form class="m-0 flex items-center gap-1.5" @submit.prevent="emit('filter', typed)">
    <input v-model="typed" name="q" :placeholder="placeholder" :aria-label="placeholder" :class="[FIELD_LOOK, FOCUS_LOOK]" />
    <button type="submit" :class="[BUTTON_LOOK, FOCUS_LOOK]">Filter</button>
  </form>
</template>
