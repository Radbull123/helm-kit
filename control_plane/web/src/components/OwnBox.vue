<script setup lang="ts">
// The box for the owner's own words; S3's form goes inside it (stylesheet.py:91, 95).
import { BOX_LOOK } from './looks';
</script>

<template>
  <div :class="[BOX_LOOK, 'px-4 py-[13px]']"><slot /></div>
</template>
