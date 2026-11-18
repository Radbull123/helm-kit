<script setup lang="ts">
// The answer block's shell; a block with no heading has only its parts (`.reply`; `reply_frame` in components.py).
defineProps<{ heading?: string }>();
</script>

<template>
  <div>
    <h3 v-if="heading" class="mt-7 mb-0 text-[14px] font-[650] text-strong">{{ heading }}</h3>
    <slot />
  </div>
</template>
