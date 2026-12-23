// The screens the front end draws, by path; any other path gets Not found, inside the frame.
import { createRouter, type Router, type RouterHistory, type RouteRecordRaw } from 'vue-router';
import type { RecordCollection } from './api/resources';
import { boardNav, BRAND, DECISIONS_NAV, DESIGN_NAV, DIGEST_NAV, QUESTIONS_NAV, WAITING_NAV } from './frame';
import { BOARD_ROUTE_PATH, DECISIONS_PATH, DESIGN_PATH, DIGEST_ROUTE_PATH, HOME_PATH, QUESTIONS_PATH, RECORD_ROUTE_PATH, recordPath, REPLY_ROUTE_PATH, SEARCH_PATH, UNLOCK_PATH, WAITING_PATH } from './paths';
import { BOARD_ROUTE, NOT_FOUND_ROUTE, RECORD_ROUTE, UNLOCK_ROUTE } from './routeNames';
import BoardScreen from './screens/BoardScreen.vue';
import DecisionsScreen from './screens/DecisionsScreen.vue';
import DesignScreen from './screens/DesignScreen.vue';
import DigestScreen from './screens/DigestScreen.vue';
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

export const TITLE_SUFFIX = ` · ${BRAND}`;
const BOARD_TITLE_SUFFIX = ' board';
const NAV_OF_COLLECTION: Readonly<Partial<Record<RecordCollection, string>>> = { questions: QUESTIONS_NAV, decisions: DECISIONS_NAV };

const routes: readonly RouteRecordRaw[] = [
  { path: HOME_PATH, component: HomeScreen, meta: { title: 'Home' } },
  { path: BOARD_ROUTE_PATH, name: BOARD_ROUTE, component: BoardScreen, props: true, meta: { title: 'Board' } },
  { path: QUESTIONS_PATH, component: QuestionsScreen, meta: { title: 'Questions', nav: QUESTIONS_NAV } },
  { path: DECISIONS_PATH, component: DecisionsScreen, meta: { title: 'Decisions', nav: DECISIONS_NAV } },
  { path: WAITING_PATH, component: WaitingScreen, meta: { title: 'Waiting for you', nav: WAITING_NAV } },
  { path: DIGEST_ROUTE_PATH, component: DigestScreen, meta: { title: 'Daily digest', nav: DIGEST_NAV } },
  { path: SEARCH_PATH, component: SearchScreen, meta: { title: 'Search' } },
  { path: RECORD_ROUTE_PATH, name: RECORD_ROUTE, component: RecordScreen, props: true, sensitive: true, meta: { title: 'Record' } },
  { path: UNLOCK_PATH, name: UNLOCK_ROUTE, component: UnlockScreen, meta: { title: 'Unlock' } },
  // The Reply page's old address: a question's address, which the record screen moves to the record's own kind.
  { path: REPLY_ROUTE_PATH, redirect: (to) => recordPath({ kind: 'question', id: String(to.params.id) }), sensitive: true },
  { path: DESIGN_PATH, component: DesignScreen, meta: { title: 'Design book', nav: DESIGN_NAV } },
  { path: '/:unknown(.*)*', name: NOT_FOUND_ROUTE, component: NotFoundScreen, meta: { title: 'Not found' } },
];

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({ history, routes: [...routes] });
  // A record's title is its id, as main's page had it; Questions and Decisions are the top-bar keys of their kinds, and a board's title is its module's, its top-bar key the board's.
  router.beforeResolve((to) => {
    if (to.name === RECORD_ROUTE) {
      to.meta.title = String(to.params.id);
      to.meta.nav = NAV_OF_COLLECTION[to.params.collection as RecordCollection] ?? '';
    }
    if (to.name === BOARD_ROUTE) {
      const module = String(to.params.module);
      to.meta.title = `${module}${BOARD_TITLE_SUFFIX}`;
      to.meta.nav = boardNav(module);
    }
  });
  router.afterEach((to) => {
    document.title = `${to.meta.title}${TITLE_SUFFIX}`;
  });
  return router;
}
