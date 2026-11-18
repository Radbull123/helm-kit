<script setup lang="ts">
// The frame every screen is drawn in: the top bar, what went wrong with the last read, the screen, and the foot.
import { computed } from 'vue';
import { RouterView, useRoute } from 'vue-router';
import { problemSentence } from './api/problems';
import { homeView } from './api/views';
import Foot from './components/Foot.vue';
import { PAGE_WIDTH_LOOK } from './components/looks';
import Note from './components/Note.vue';
import TopBar from './components/TopBar.vue';
import { useView } from './composables/useView';
import { footLine, navigationFor } from './frame';

const route = useRoute();
const { meta, error } = useView(homeView);
const links = computed(() => navigationFor(meta.value));
</script>

<template>
  <TopBar :links="links" :current="route.meta.nav ?? ''" />
  <div v-if="error" :class="PAGE_WIDTH_LOOK"><Note>{{ problemSentence(error) }}</Note></div>
  <RouterView />
  <Foot v-if="meta">{{ footLine(meta) }}</Foot>
  <Foot v-if="meta && meta.failure_note">{{ meta.failure_note }}</Foot>
</template>
