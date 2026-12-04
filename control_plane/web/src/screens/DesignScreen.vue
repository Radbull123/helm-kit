<script setup lang="ts">
// The design book: the shared parts drawn from invented samples, so a screen and the book show one look.
import { MONO_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import PartSample from '../design/PartSample.vue';
import { BOOK_RULES, colourTokens } from '../design/samples';
import themeText from '../styles/theme.css?raw';

const swatches = colourTokens(themeText).map((name) => ({ name, style: { background: `var(--color-${name})` } }));
</script>

<template>
  <Page>
    <h1>Design book</h1>
    <p class="text-[13px] text-muted">The parts every screen is built from, drawn by those same parts from invented samples. A part with no sample here fails a test.</p>
    <PartSample title="Rules" :parts="[]">
      <ul class="m-0 list-disc pl-5 text-[13.5px]"><li v-for="rule in BOOK_RULES" :key="rule">{{ rule }}</li></ul>
    </PartSample>
    <PartSample title="Colour tokens" :parts="[]">
      <div class="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-2">
        <div v-for="swatch in swatches" :key="swatch.name" class="flex items-center gap-2">
          <span class="inline-block size-6 flex-none rounded-md border border-line" :style="swatch.style"></span>
          <span :class="MONO_LOOK">--color-{{ swatch.name }}</span>
        </div>
      </div>
    </PartSample>
  </Page>
</template>
