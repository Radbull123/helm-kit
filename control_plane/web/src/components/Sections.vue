<script setup lang="ts" generic="Section extends { readonly name: string }">
// Titled text blocks of a record; the caller draws each body, as plain text or as TokenText (stylesheet.py:83-84).
defineProps<{ sections: readonly Section[] }>();
defineSlots<{ body(props: { section: Section }): unknown }>();
</script>

<template>
  <div v-for="section in sections" :key="section.name">
    <h3 class="mt-5 mb-[5px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint">{{ section.name }}</h3>
    <div class="max-w-[76ch] whitespace-pre-wrap wrap-anywhere"><slot name="body" :section="section" /></div>
  </div>
</template>
