<script setup lang="ts">
// One card for every object: kind and id with the priority at the right, the title, its brief when it has one, one context
// line, the chips and one foot line (`.card`); a card is drawn from a CardModel and knows no record kind.
import { computed } from 'vue';
import type { CardModel } from '../cards/cardOf';
import { BRIEF_LABEL } from '../record/briefOf';
import { NO_PR_LINKS } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import Label from './Label.vue';
import { CARD_BODY_LOOK, CARD_BODY_SCROLL_LOOK, CARD_LOOK, CARD_TITLE_LOOK, ROW_LOOK } from './looks';
import Pill from './Pill.vue';
import Pri from './Pri.vue';
import RecordLink from './RecordLink.vue';

const props = defineProps<{ card: CardModel; scrolling?: boolean }>();
// A scrolling body is one labelled stop for the keyboard, so arrow and page keys can reach all of the text.
const bodyAttributes = computed(() => (props.scrolling
  ? { class: [CARD_BODY_LOOK, CARD_BODY_SCROLL_LOOK], tabindex: 0, role: 'region', 'aria-label': `Text of ${props.card.id}` }
  : { class: CARD_BODY_LOOK }));
// The small capitals of the card's kind row and of its Brief label.
const LABEL_LOOK = 'text-[11px] font-semibold uppercase tracking-[.06em] text-faint';
// A board card shows the brief's first lines as flowing text; a hover card shows it whole, as written, inside its scrolling body.
const BRIEF_CLAMPED_LOOK = 'm-0 whitespace-normal line-clamp-4';
const BRIEF_WHOLE_LOOK = 'm-0 whitespace-pre-wrap wrap-anywhere';
</script>

<template>
  <article :aria-label="card.id" :class="CARD_LOOK">
    <div :class="['flex items-center gap-2', LABEL_LOOK]">
      <span class="flex-none">{{ card.kind }}</span>
      <RecordLink :target="card.target" mono class="font-normal normal-case tracking-normal">{{ card.id }}</RecordLink>
      <Pri v-if="card.priority" :priority="card.priority" class="ml-auto" />
    </div>
    <div v-bind="bodyAttributes">
      <div :class="CARD_TITLE_LOOK"><RecordText :text="card.title" :named="card.named" :linking="NO_PR_LINKS" /></div>
      <p v-if="card.description" class="m-0 whitespace-normal"><RecordText :text="card.description" :named="card.named" :linking="NO_PR_LINKS" /></p>
      <div v-if="card.brief" role="group" :aria-label="BRIEF_LABEL" class="flex flex-col gap-1">
        <span :class="LABEL_LOOK">{{ BRIEF_LABEL }}</span>
        <p :class="scrolling ? BRIEF_WHOLE_LOOK : BRIEF_CLAMPED_LOOK">{{ card.brief }}</p>
      </div>
    </div>
    <div v-if="card.context" class="-mt-1 text-[13px] text-muted">{{ card.context }}</div>
    <div v-if="card.chips.length > 0" :class="ROW_LOOK">
      <template v-for="(chip, position) in card.chips" :key="position">
        <slot v-if="chip.kind === 'pill'" name="status" :status="chip.text"><Pill :status="chip.text" /></slot>
        <Label v-else :text="chip.text" :hue="chip.hue" />
      </template>
    </div>
    <div v-if="card.foot" :class="ROW_LOOK">{{ card.foot }}</div>
    <div v-if="$slots.default" :class="ROW_LOOK"><slot /></div>
  </article>
</template>
