<script setup lang="ts">
// One card for every object: kind and id with the priority at the right, the title, one context line, the chips and one
// foot line (`.card`); a card is drawn from a CardModel and knows no record kind.
import type { CardModel } from '../cards/cardOf';
import { targetPath } from '../paths';
import { NO_PR_LINKS } from '../record/recordParts';
import RecordText from '../record/RecordText.vue';
import Label from './Label.vue';
import { CARD_LOOK, CARD_TITLE_LOOK, ROW_LOOK } from './looks';
import Pill from './Pill.vue';
import Pri from './Pri.vue';
import TextLink from './TextLink.vue';

defineProps<{ card: CardModel }>();
</script>

<template>
  <article :aria-label="card.id" :class="CARD_LOOK">
    <div class="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[.06em] text-faint">
      <span class="flex-none">{{ card.kind }}</span>
      <TextLink :to="targetPath(card.target)" mono class="font-normal normal-case tracking-normal">{{ card.id }}</TextLink>
      <Pri v-if="card.priority" :priority="card.priority" class="ml-auto" />
    </div>
    <div :class="CARD_TITLE_LOOK"><RecordText :text="card.title" :named="card.named" :linking="NO_PR_LINKS" /></div>
    <p v-if="card.description" class="m-0 line-clamp-3 whitespace-normal"><RecordText :text="card.description" :named="card.named" :linking="NO_PR_LINKS" /></p>
    <div v-if="card.context" class="-mt-1 text-[13px] text-muted">{{ card.context }}</div>
    <div v-if="card.chips.length > 0" :class="ROW_LOOK">
      <template v-for="(chip, position) in card.chips" :key="position">
        <Pill v-if="chip.kind === 'pill'" :status="chip.text" />
        <Label v-else :text="chip.text" :hue="chip.hue" />
      </template>
    </div>
    <div v-if="card.foot" :class="ROW_LOOK">{{ card.foot }}</div>
    <div v-if="$slots.default" :class="ROW_LOOK"><slot /></div>
  </article>
</template>
