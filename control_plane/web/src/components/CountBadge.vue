<script setup lang="ts">
// How many things wait, beside the link to them (stylesheet.py:26).
defineProps<{ count: number }>();
</script>

<template>
  <span class="ml-1.5 rounded-full bg-accent-solid px-[7px] py-px text-[11px] font-bold text-on-solid">{{ count }}</span>
</template>
