import { flushPromises, mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
import { createMemoryHistory, createRouter } from 'vue-router';
import { expect, test } from 'vitest';
import { NOT_FOUND_ROUTE } from '../routeNames';
import TextLink from './TextLink.vue';

const Blank = defineComponent({ render: () => null });  // no template: the runtime build has no compiler
const DRAWN_PATH = '/drawn';

test.each([
  ['a path the front end draws', DRAWN_PATH, DRAWN_PATH],
  ['a path only the server draws', '/', '/board/billing'],
])('textLink__when_it_points_at_%s__then_the_router_ends_at_%s', async (_case, routeAfterClick, to) => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: Blank }, { path: DRAWN_PATH, component: Blank },
      { path: '/:unknown(.*)*', name: NOT_FOUND_ROUTE, component: Blank }],
  });
  await router.push('/');
  const wrapper = mount(TextLink, { props: { to }, slots: { default: 'go' }, global: { plugins: [router] } });
  await wrapper.get('a').trigger('click');
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe(routeAfterClick);
  expect(wrapper.get('a').attributes('href')).toBe(to);
});
