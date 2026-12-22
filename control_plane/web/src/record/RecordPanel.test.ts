// The record page as a screen mounts it: where the state badge appears, a settled action also names and links the action that settled it;
// a record's brief shows in its own block, apart from the record's sections; its bottom line shows once, under the title.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { createMemoryHistory } from 'vue-router';
import type { RecordReply } from '../api/resources';
import { createAppRouter } from '../router';
import { NO_PR_LINKS } from './recordParts';
import RecordPanel from './RecordPanel.vue';
import { BRIEF_BLOCK, MISSING_FILE_BRIEF, relatedRecord, reply, SHOWN_BRIEF, SHOWN_LINE, SUMMARY_BLOCK } from './replyFixtures';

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

const CONTEXT = 'The tax office asks for one series.';

/** The text under the record's own Context heading, or null when it has none. */
function contextText(element: Element): string | null {
  const heading = [...element.querySelectorAll('h3')].find((found) => found.textContent === 'Context');
  return heading?.nextElementSibling?.textContent ?? null;
}

test.each<[string, RecordReply, readonly string[] | null, string | null]>([
  ['a task with a shown brief', reply('task', {}, { brief: SHOWN_BRIEF }), ['Brief', SHOWN_LINE], null],
  ['a question with a brief and its own Context section', reply('question', {}, { brief: SHOWN_BRIEF,
    sections: [{ name: 'Context', text: CONTEXT }, { name: 'Question', text: 'Per year or per customer?' }] }), ['Brief', SHOWN_LINE], CONTEXT],
  ['a task with an unresolved brief', reply('task', {}, { brief: MISSING_FILE_BRIEF }), ['Brief', MISSING_FILE_BRIEF.file, MISSING_FILE_BRIEF.anchor], null],
  ['a task with no brief', reply('task', {}), null, null],
])('recordPanel__when_drawn_for_%s__then_its_brief_has_one_block_of_its_own_else_none', async (_case, record, named, context) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');

  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS }, global: { plugins: [router] } });
  const blocks = wrapper.findAll(BRIEF_BLOCK).map((block) => block.text());

  // One block missing none of the parts it must name, or none; the Context section keeps its own text only.
  expect([blocks.map((text) => (named ?? []).filter((part) => !text.includes(part))), contextText(wrapper.element)])
    .toEqual([named === null ? [] : [[]], context]);
});

const NAMED_DECISION = { kind: 'decision', id: 'D-billing-9105' } as const;
const BOTTOM_LINE = `Number invoices per year, as ${NAMED_DECISION.id} says; the count restarts each January.`;

test('recordPanel__when_the_record_has_a_bottom_line__then_it_shows_once_in_a_summary_block_right_under_the_title', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  // An escalation, whose rail lists every field it does not hide.
  const record = reply('escalation', { bottom_line: BOTTOM_LINE }, { mentions: [NAMED_DECISION] });

  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS }, global: { plugins: [router] } });
  const underTitle = wrapper.get('h1').element.nextElementSibling;
  const linked = wrapper.findAll(`${SUMMARY_BLOCK} a`).map((link) => link.attributes('href'));

  expect([underTitle?.matches(SUMMARY_BLOCK), underTitle?.textContent, wrapper.text().split(BOTTOM_LINE).length - 1, linked])
    .toEqual([true, `Summary${BOTTOM_LINE}`, 1, ['/decisions/D-billing-9105']]);
});

test.each<[string, RecordReply]>([
  ['a question with no bottom line', reply('question', {})],
  ['a task whose feature has none', reply('task', { bottom_line: null })],
  ['a decision whose bottom line is only spaces', reply('decision', { bottom_line: '  ' })],
])('recordPanel__when_drawn_for_%s__then_it_has_no_summary_block', async (_case, record) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');

  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS }, global: { plugins: [router] } });

  expect(wrapper.findAll(SUMMARY_BLOCK)).toHaveLength(0);
});
