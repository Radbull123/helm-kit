<script setup lang="ts" generic="Section extends { readonly name: string }">
// Titled text blocks of a record; the caller draws each body, as plain text or as RecordText (`.sec`).
import { SECTION_HEADING_LOOK } from './looks';

defineProps<{ sections: readonly Section[] }>();
defineSlots<{ body(props: { section: Section }): unknown }>();
</script>

<template>
  <div v-for="(section, position) in sections" :key="position">
    <h3 :class="SECTION_HEADING_LOOK">{{ section.name }}</h3>
    <div class="max-w-[76ch] whitespace-pre-wrap wrap-anywhere"><slot name="body" :section="section" /></div>
  </div>
</template>
