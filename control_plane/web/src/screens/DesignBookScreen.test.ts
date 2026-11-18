import { mount } from '@vue/test-utils';
import type { Component } from 'vue';
import { createMemoryHistory } from 'vue-router';
import { expect, test } from 'vitest';
import { createAppRouter } from '../router';
import DesignBookScreen from './DesignBookScreen.vue';

const PARTS = import.meta.glob<{ default: Component }>('../components/*.vue', { eager: true });
const FRAME_PARTS = ['TopBar', 'NavLink', 'CountBadge', 'Foot'];  // drawn by App on every page, /design included
const PART_NAME = /([^/]+)\.vue$/;

test('designBook__when_drawn__then_it_shows_every_part_the_screens_are_built_from', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/design');
  const book = mount(DesignBookScreen, { global: { plugins: [router] } });

  const missing = Object.entries(PARTS)
    .map(([path, part]) => ({ name: PART_NAME.exec(path)?.[1] ?? path, part: part.default }))
    // A part that renders nothing still has an instance, so it counts as shown only where it drew an element.
    .filter(({ name, part }) => !FRAME_PARTS.includes(name) && !book.findAllComponents(part).some((shown) => shown.element instanceof Element))
    .map(({ name }) => name);

  expect(missing).toEqual([]);
});
