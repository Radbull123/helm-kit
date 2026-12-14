// The badge a screen draws for a record's state, mounted as the record page, the related table and the lists mount it, with the app's router.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { createMemoryHistory } from 'vue-router';
import type { RecordSummary } from '../api/resources';
import Pill from '../components/Pill.vue';
import { createAppRouter } from '../router';
import RecordState from './RecordState.vue';
import { reply } from './replyFixtures';

async function mountState(summary: RecordSummary) {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  return mount(RecordState, { props: { summary }, global: { plugins: [router] } });
}

test('recordState__when_the_summary_is_settled__then_its_pill_shows_the_status_and_links_the_settler', async () => {
  const wrapper = await mountState(reply('action', {}, { status: 'succeeded', settled_by: { kind: 'action', id: 'A-billing-9102' } }));

  expect({
    pill: wrapper.findComponent(Pill).text(),
    links: wrapper.findAll('a').map((link) => [link.text(), link.attributes('href')]),
    endsWith: wrapper.text().endsWith('settled by A-billing-9102'),
  }).toEqual({ pill: 'succeeded', links: [['A-billing-9102', '/actions/A-billing-9102']], endsWith: true });
});

test('recordState__when_the_summary_is_not_settled__then_its_pill_shows_the_status_and_no_link', async () => {
  const wrapper = await mountState(reply('action', {}, { status: 'requested', settled_by: null }));

  expect({ pill: wrapper.findComponent(Pill).text(), text: wrapper.text(), links: wrapper.findAll('a').length })
    .toEqual({ pill: 'requested', text: 'requested', links: 0 });
});
