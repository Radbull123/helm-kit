import { createMemoryHistory } from 'vue-router';
import { expect, test } from 'vitest';
import { NOT_FOUND_ROUTE } from './routeNames';
import { createAppRouter, TITLE_SUFFIX } from './router';

test.each([
  ['a filter changes', ['/modules/billing/board', '/modules/billing/board?status=done'], 'billing'],
  ['the module changes', ['/modules/billing/board', '/modules/shipping/board'], 'shipping'],
] as const)('router__when_a_board_is_open_and_%s__then_the_title_and_top_bar_name_its_module', async (_case, paths, module) => {
  const router = createAppRouter(createMemoryHistory());
  for (const path of paths) await router.push(path);
  expect(document.title).toBe(`${module} board${TITLE_SUFFIX}`);
  expect(router.currentRoute.value.meta.nav).toBe(`board:${module}`);
});

test('router__when_a_record_address_is_written_in_another_case__then_it_is_not_found', () => {
  expect(createAppRouter(createMemoryHistory()).resolve('/TASKS/BIL-001').name).toBe(NOT_FOUND_ROUTE);
});
