import { mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { expect, test } from 'vitest';
import { createAppRouter } from '../router';
import Card from './Card.vue';

test.each([
  ['every row', { kind: 'Decision', record: { id: 'D-T-0001', kind: 'decision' as const }, priority: 'P1', context: 'Decided by a team lead', foot: 'Recorded 2026-11-01' },
    { title: 'Invoices go out in euro', chips: 'active' },
    ['DecisionD-T-0001P1', 'Invoices go out in euro', 'Decided by a team lead', 'active', 'Recorded 2026-11-01']],
  ['only a title', {}, { title: 'billing' }, ['billing']],
  ['an empty foot and no chips', { context: 'In iteration one', foot: '' }, { title: 'Export reports' }, ['Export reports', 'In iteration one']],
])('card__when_given_%s__then_it_draws_only_those_rows', async (_case, props, slots, rows) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const card = mount(Card, { props, slots, global: { plugins: [router] } });
  expect(Array.from(card.get('article').element.children, (row) => row.textContent?.trim())).toEqual(rows);
});
