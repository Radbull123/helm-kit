import { mount } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { expect, test } from 'vitest';
import { createAppRouter } from '../router';
import TokenText from './TokenText.vue';

const PR_BASE = 'https://github.com/acme/app/pull/';

test.each([
  ['text that looks like markup', [{ text: '<script>alert(1)</script>' }], PR_BASE, '<script>alert(1)</script>', []],
  ['an id', [{ text: 'see ' }, { id: 'BIL-001', kind: 'task' as const }], PR_BASE, 'see BIL-001', [{ text: 'BIL-001', href: '/tasks/BIL-001' }]],
  ['a PR with a base', [{ pr: 42 }], PR_BASE, '#42', [{ text: '#42', href: `${PR_BASE}42` }]],
  ['a PR without a base', [{ pr: 42 }], null, '#42', []],
])('tokenText__when_it_holds_%s__then_only_ids_and_based_prs_are_links', async (_case, tokens, prUrlBase, text, links) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const wrapper = mount(TokenText, { props: { tokens, prUrlBase }, global: { plugins: [router] } });
  expect(wrapper.text()).toBe(text);
  expect(wrapper.find('script').exists()).toBe(false);
  expect(wrapper.findAll('a').map((link) => ({ text: link.text(), href: link.attributes('href') }))).toEqual(links);
});
