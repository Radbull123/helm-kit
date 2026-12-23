<script setup lang="ts">
// The daily digest: the days beside one day's page. The address picks the day, and /digest alone opens the newest.
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { firstProblem } from '../api/problems';
import { digestDayResource, digestsResource } from '../api/resources';
import Note from '../components/Note.vue';
import Page from '../components/Page.vue';
import ScreenProblem from '../components/ScreenProblem.vue';
import { useResource } from '../composables/useResource';
import DayPicker from '../digest/DayPicker.vue';
import DigestDay from '../digest/DigestDay.vue';

const NO_DIGEST = 'No digest yet. Helm writes one with harness digest build.';
const route = useRoute();
const { value: list, problem: listProblem } = useResource(digestsResource);
const days = computed(() => list.value?.items ?? []);
const day = computed(() => String(route.params.day ?? '') || days.value[0]?.day);
const { value: view, problem: dayProblem } = useResource(() => digestDayResource(day.value ?? ''), () => day.value !== undefined);
const problem = computed(() => firstProblem([listProblem.value, dayProblem.value]));
</script>

<template>
  <ScreenProblem :problem="problem" />
  <Page>
    <div class="grid grid-cols-[180px_minmax(0,1fr)] items-start gap-8 max-wide:block">
      <DayPicker :days="days" :current="day" />
      <div>
        <Note v-if="list !== undefined && days.length === 0">{{ NO_DIGEST }}</Note>
        <DigestDay v-if="view !== undefined" :key="view.day" :view="view" />
      </div>
    </div>
  </Page>
</template>
