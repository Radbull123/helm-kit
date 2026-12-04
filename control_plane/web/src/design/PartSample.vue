<script setup lang="ts">
// One group on the design book: a heading, an optional note, then the parts drawn in the slot, tagged with the part names they show.
defineProps<{ title: string; parts: readonly string[]; note?: string }>();
</script>

<template>
  <section :data-parts="parts.join(' ')">
    <h2>{{ title }}</h2>
    <p v-if="note" class="mb-2.5 text-[13px] text-muted">{{ note }}</p>
    <slot />
  </section>
</template>
