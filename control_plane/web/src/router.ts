// The screens the front end draws, by path; any other path gets Not found, inside the frame.
import { createRouter, type Router, type RouterHistory, type RouteRecordRaw } from 'vue-router';
import type { RecordCollection } from './api/resources';
import { BRAND, DECISIONS_NAV, QUESTIONS_NAV } from './frame';
import { RECORD_ROUTE_PATH } from './paths';
import { NOT_FOUND_ROUTE, RECORD_ROUTE } from './routeNames';
import NotFoundScreen from './screens/NotFoundScreen.vue';
import RecordScreen from './screens/RecordScreen.vue';

declare module 'vue-router' {
  interface RouteMeta {
    title: string;
    nav?: string;
  }
}

export const TITLE_SUFFIX = ` · ${BRAND}`;
const NAV_OF_COLLECTION: Readonly<Partial<Record<RecordCollection, string>>> = { questions: QUESTIONS_NAV, decisions: DECISIONS_NAV };

const routes: readonly RouteRecordRaw[] = [
  { path: RECORD_ROUTE_PATH, name: RECORD_ROUTE, component: RecordScreen, props: true, sensitive: true, meta: { title: 'Record' } },
  { path: '/:unknown(.*)*', name: NOT_FOUND_ROUTE, component: NotFoundScreen, meta: { title: 'Not found' } },
];

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({ history, routes: [...routes] });
  // A record's title is its id, as main's page had it; Questions and Decisions are the top-bar keys of their kinds.
  router.beforeResolve((to) => {
    if (to.name === RECORD_ROUTE) {
      to.meta.title = String(to.params.id);
      to.meta.nav = NAV_OF_COLLECTION[to.params.collection as RecordCollection] ?? '';
    }
  });
  router.afterEach((to) => {
    document.title = `${to.meta.title}${TITLE_SUFFIX}`;
  });
  return router;
}
