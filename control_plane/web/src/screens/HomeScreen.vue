<script setup lang="ts">
// Where things stand: each module's tasks by status and its open questions, then the newest decisions
// (pages.py:179-183, 212-221).
import type { components } from '../api/types.gen';
import { homeView } from '../api/views';
import Card from '../components/Card.vue';
import { CARDS_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import TextLink from '../components/TextLink.vue';
import { useView } from '../composables/useView';
import { boardPath, questionsPath } from '../paths';

type Summary = components['schemas']['Summary'];

const { view } = useView(homeView);

function decisionFoot(decision: Summary): string {
  const parts = [decision.created ? `Recorded ${decision.created}` : '', decision.question ? `question ${decision.question}` : ''];
  return parts.filter((part) => part !== '').join(' · ');
}
</script>

<template>
  <Page v-if="view">
    <h1>Where things stand</h1>
    <div :class="CARDS_LOOK">
      <Card v-for="module in view.modules" :key="module.module">
        <template #title><TextLink :to="boardPath(module.module)">{{ module.module }}</TextLink></template>
        <template #chips>
          <template v-for="(count, status) in module.counts" :key="status"><Pill :status="String(status)" /><span>{{ count }}</span></template>
        </template>
        <template #foot><TextLink :to="questionsPath(module.module)">{{ module.open_questions }} open questions</TextLink></template>
      </Card>
    </div>
    <h2>Newest decisions</h2>
    <div :class="CARDS_LOOK">
      <Card v-for="decision in view.newest_decisions" :key="decision.id" kind="Decision" :record-id="decision.id"
            :context="`Decided by ${decision.decided_by || 'unknown'}`" :foot="decisionFoot(decision)">
        <template #title>{{ decision.title }}</template>
        <template #chips><Pill :status="decision.status" /></template>
      </Card>
    </div>
  </Page>
</template>
