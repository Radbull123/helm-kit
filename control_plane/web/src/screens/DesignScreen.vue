<script setup lang="ts">
// The design book: the shared parts drawn from invented samples, so a screen and the book show one look.
import Label from '../components/Label.vue';
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, LABEL_LOOKS, MONO_LOOK, PILL_LOOKS, PRI_LOOKS } from '../components/looks';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import PartSample from '../design/PartSample.vue';
import { BOOK_RULES, colourTokens, lookNames, UNLISTED_PRIORITIES, UNLISTED_STATUS } from '../design/samples';
import themeText from '../styles/theme.css?raw';

const swatches = colourTokens(themeText).map((name) => ({ name, style: { background: `var(--color-${name})` } }));
const pillSamples = [...lookNames(PILL_LOOKS), UNLISTED_STATUS];
const prioritySamples = [...lookNames(PRI_LOOKS), ...UNLISTED_PRIORITIES];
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
    <PartSample title="Status pill" :parts="['Pill']" note="The last pill is a status no look names, in the fallback look.">
      <div class="flex flex-wrap gap-2"><Pill v-for="status in pillSamples" :key="status" :status="status" /></div>
    </PartSample>
    <PartSample title="Labels" :parts="['Label']">
      <div class="flex flex-wrap gap-2"><Label v-for="hue in lookNames(LABEL_LOOKS)" :key="hue" :text="hue" :hue="hue" /></div>
    </PartSample>
    <PartSample title="Priority" :parts="['Pri']" note="P3 and no priority take the fallback look; no priority reads as a dash.">
      <div class="flex flex-wrap gap-2"><Pri v-for="(priority, position) in prioritySamples" :key="position" :priority="priority" /></div>
    </PartSample>
    <PartSample title="Button looks" :parts="[]">
      <div class="flex flex-wrap gap-2">
        <button v-for="look in lookNames(BTN_LOOKS)" :key="look" type="button" :class="[BTN_BASE, BTN_LOOKS[look], FOCUS_LOOK]">{{ look }}</button>
      </div>
    </PartSample>
  </Page>
</template>
