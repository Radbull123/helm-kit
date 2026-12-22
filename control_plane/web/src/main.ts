// The app: its router, Vue Query for every read, and the design book's stylesheet.
import './styles/theme.css';
import { VueQueryPlugin } from '@tanstack/vue-query';
import { createApp } from 'vue';
import { createWebHistory } from 'vue-router';
import App from './App.vue';
import { QUERY_DEFAULTS } from './queryDefaults';
import { createAppRouter } from './router';

createApp(App).use(createAppRouter(createWebHistory())).use(VueQueryPlugin, { queryClientConfig: { defaultOptions: QUERY_DEFAULTS } }).mount('#app');
