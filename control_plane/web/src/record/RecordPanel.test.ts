// The record page as a screen mounts it: where the state badge appears, a settled action also names and links the action that settled it.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { createMemoryHistory } from 'vue-router';
import { createAppRouter } from '../router';
import { NO_PR_LINKS } from './recordParts';
import RecordPanel from './RecordPanel.vue';
import { relatedRecord, reply } from './replyFixtures';

const PAGE_SETTLER = { kind: 'action', id: 'A-billing-9102' } as const;
const ROW_SETTLER = { kind: 'action', id: 'A-billing-9104' } as const;

test('recordPanel__when_the_record_and_a_related_row_are_settled__then_each_state_links_its_settler', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const settledRow = { ...relatedRecord('actions', 'A-billing-9103', null), kind: 'action' as const, status: 'failed', settled_by: ROW_SETTLER };
  const page = reply('action', {}, { id: 'A-billing-9101', status: 'succeeded', settled_by: PAGE_SETTLER, related: [settledRow] });

  const wrapper = mount(RecordPanel, { props: { reply: page, linking: NO_PR_LINKS }, global: { plugins: [router] } });

  // The record's own settler first, then the related row's id and its settler.
  expect(wrapper.findAll('a').map((link) => [link.text(), link.attributes('href')])).toEqual([
    ['A-billing-9102', '/actions/A-billing-9102'],
    ['A-billing-9103', '/actions/A-billing-9103'],
    ['A-billing-9104', '/actions/A-billing-9104'],
  ]);
});
