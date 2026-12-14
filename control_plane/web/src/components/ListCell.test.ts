// A list's state cell, mounted as a list row mounts it: a settled action also names and links the action that settled it.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { createMemoryHistory } from 'vue-router';
import { reply } from '../record/replyFixtures';
import { createAppRouter } from '../router';
import ListCell from './ListCell.vue';

test('listCell__when_the_state_cell_of_a_settled_action_is_drawn__then_it_links_the_settler', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const row = reply('action', {}, { status: 'succeeded', settled_by: { kind: 'action', id: 'A-billing-9102' } });

  const wrapper = mount(ListCell, { props: { cell: 'state', row }, global: { plugins: [router] } });

  expect(wrapper.findAll('a').map((link) => [link.text(), link.attributes('href')])).toEqual([['A-billing-9102', '/actions/A-billing-9102']]);
});
