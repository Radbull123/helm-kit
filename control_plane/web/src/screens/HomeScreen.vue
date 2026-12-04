<script setup lang="ts">
// Home: where every module stands, its tasks per board column and its open questions, then the newest decisions.
import { computed } from 'vue';
import { firstProblem } from '../api/problems';
import { collectionResource, memoryResource } from '../api/resources';
import { BOARD_COLUMNS } from '../board/boardView';
import { decisionCard } from '../cards/cardOf';
import Card from '../components/Card.vue';
import { CARD_LOOK, CARD_TITLE_LOOK, CARDS_LOOK, ROW_LOOK } from '../components/looks';
import Page from '../components/Page.vue';
import Pill from '../components/Pill.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import TextLink from '../components/TextLink.vue';
import { useResource } from '../composables/useResource';
import { HOME_DECISIONS, HOME_QUESTIONS, moduleCounts, questionsOfModule } from '../home/homeView';
import { boardPath } from '../paths';

const { value: memory } = useResource(memoryResource);
const { value: tasks, problem: tasksProblem } = useResource(() => collectionResource('tasks', {}));
const { value: questions, problem: questionsProblem } = useResource(() => collectionResource('questions', HOME_QUESTIONS));
const { value: decisions, problem: decisionsProblem } = useResource(() => collectionResource('decisions', HOME_DECISIONS));
const modules = computed(() => moduleCounts(memory.value?.modules ?? [], tasks.value?.items ?? [], questions.value?.items ?? []));
const newest = computed(() => (decisions.value?.items ?? []).map(decisionCard));
const problem = computed(() => firstProblem([tasksProblem.value, questionsProblem.value, decisionsProblem.value]));
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <h1>Where things stand</h1>
    <div :class="CARDS_LOOK">
      <article v-for="entry in modules" :key="entry.module" :aria-label="entry.module" :class="CARD_LOOK">
        <div :class="CARD_TITLE_LOOK"><TextLink :to="boardPath(entry.module)">{{ entry.module }}</TextLink></div>
        <div :class="ROW_LOOK">
          <template v-for="status in BOARD_COLUMNS" :key="status"><Pill :status="status" /><span>{{ entry.counts[status] }}</span></template>
        </div>
        <div :class="ROW_LOOK"><TextLink :to="questionsOfModule(entry.module)">{{ entry.openQuestions }} open questions</TextLink></div>
      </article>
    </div>
    <h2>Newest decisions</h2>
    <div :class="CARDS_LOOK"><Card v-for="card in newest" :key="card.id" :card="card" /></div>
  </Page>
</template>
