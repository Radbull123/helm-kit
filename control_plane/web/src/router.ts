// The screens the front end draws, by path; any other path gets the Not found screen, inside the frame.
import { createRouter, type Router, type RouterHistory, type RouteRecordRaw } from 'vue-router';
import { BRAND } from './frame';
import { NOT_FOUND_ROUTE } from './routeNames';
import HomeScreen from './screens/HomeScreen.vue';
import NotFoundScreen from './screens/NotFoundScreen.vue';

declare module 'vue-router' {
  interface RouteMeta {
    title: string;
    nav?: string;
  }
}

export const TITLE_SUFFIX = ` · ${BRAND}`;

const routes: readonly RouteRecordRaw[] = [
  { path: '/', component: HomeScreen, meta: { title: 'Home' } },
  { path: '/:unknown(.*)*', name: NOT_FOUND_ROUTE, component: NotFoundScreen, meta: { title: 'Not found' } },
];

export function createAppRouter(history: RouterHistory): Router {
  const router = createRouter({ history, routes: [...routes] });
  router.afterEach((to) => {
    document.title = `${to.meta.title}${TITLE_SUFFIX}`;
  });
  return router;
}
