<script setup lang="ts">
// The page shell: its width and padding, and the h1 and h2 look of every page (stylesheet.py:62-64, 129).
const PAGE_LOOK = 'mx-auto max-w-[1500px] px-5 pt-[18px] pb-12 max-wide:px-4 max-wide:pt-3.5 max-wide:pb-10 '
  + '[&_h1]:mt-0 [&_h1]:mb-3.5 [&_h1]:text-[20px] [&_h1]:font-[650] [&_h1]:text-strong '
  + '[&_h2]:mt-7 [&_h2]:mb-2.5 [&_h2]:text-[13px] [&_h2]:font-semibold [&_h2]:uppercase [&_h2]:tracking-[.06em] [&_h2]:text-muted';
</script>

<template>
  <div :class="PAGE_LOOK"><slot /></div>
</template>
