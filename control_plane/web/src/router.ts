// The screens the front end draws, by path; any other path gets the Not found screen, inside the frame.
import { createRouter, type Router, type RouterHistory, type RouteRecordRaw } from 'vue-router';
import type { RecordCollection } from './api/tokens';
import { boardNav, BRAND, DESIGN_NAV } from './frame';
import { BOARD_ROUTE_PATH, DECISIONS_PATH, DESIGN_PATH, HOME_PATH, QUESTIONS_PATH, RECORD_ROUTE_PATH, SEARCH_PATH, UNLOCK_PATH, WAITING_PATH } from './paths';
import { BOARD_ROUTE, NOT_FOUND_ROUTE, RECORD_ROUTE } from './routeNames';
import BoardScreen from './screens/BoardScreen.vue';
import DecisionsScreen from './screens/DecisionsScreen.vue';
import DesignBookScreen from './screens/DesignBookScreen.vue';
import HomeScreen from './screens/HomeScreen.vue';
import NotFoundScreen from './screens/NotFoundScreen.vue';
import QuestionsScreen from './screens/QuestionsScreen.vue';
import RecordScreen from './screens/RecordScreen.vue';
import SearchScreen from './screens/SearchScreen.vue';
import UnlockScreen from './screens/UnlockScreen.vue';
import WaitingScreen from './screens/WaitingScreen.vue';

declare module 'vue-router' {
  interface RouteMeta {
    title: string;
    nav?: string;
  }
}

// A record's top-bar key: Questions and Decisions are lists of its kind; the other kinds have no list in the top bar.
const NAV_OF_COLLECTION: Readonly<Partial<Record<RecordCollection, string>>> = { questions: 'questions', decisions: 'decisions' };

export const TITLE_SUFFIX = ` · ${BRAND}`;

const routes: readonly RouteRecordRaw[] = [
  { path: HOME_PATH, component: HomeScreen, meta: { title: 'Home' } },
  { path: DESIGN_PATH, component: DesignBookScreen, meta: { title: 'Design book', nav: DESIGN_NAV } },
  { path: BOARD_ROUTE_PATH, name: BOARD_ROUTE, component: BoardScreen, props: true, meta: { title: 'Board' } },
  { path: QUESTIONS_PATH, component: QuestionsScreen, meta: { title: 'Questions', nav: 'questions' } },
  { path: DECISIONS_PATH, component: DecisionsScreen, meta: { title: 'Decisions', nav: 'decisions' } },
  { path: SEARCH_PATH, component: SearchScreen, meta: { title: 'Search' } },
  { path: RECORD_ROUTE_PATH, name: RECORD_ROUTE, component: RecordScreen, props: true, sensitive: true, meta: { title: 'Record' } },
  { path: UNLOCK_PATH, component: UnlockScreen, meta: { title: 'Unlock' } },
  { path: WAITING_PATH, component: WaitingScreen, meta: { title: 'Waiting for you', nav: 'waiting' } },
  { path: '/:unknown(.*)*', name: NOT_FOUND_ROUTE, component: NotFoundScreen, meta: { title: 'Not found' } },
];

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({ history, routes: [...routes] });
  // A board's title and top-bar link are named for its module, as the Python board's were (frame.ts navigationFor). A global hook runs on
  // every navigation; a route's own beforeEnter skips a change of query or module, and the board would lose both.
  router.beforeResolve((to) => {
    if (to.name === BOARD_ROUTE) {
      const module = String(to.params.module);
      to.meta.title = `${module} board`;
      to.meta.nav = boardNav(module);
    }
    if (to.name === RECORD_ROUTE) {
      to.meta.title = String(to.params.id);  // the record page's title was its id
      to.meta.nav = NAV_OF_COLLECTION[to.params.collection as RecordCollection] ?? '';
    }
  });
  router.afterEach((to) => {
    document.title = `${to.meta.title}${TITLE_SUFFIX}`;
  });
  return router;
}
