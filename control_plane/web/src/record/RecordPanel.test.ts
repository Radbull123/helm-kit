// The record page as a screen mounts it: where the state badge appears, a settled action also names and links the action that settled it;
// its bottom line shows once, under the state; everything else it holds is in a closed Details, the brief in a block of its own.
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

test('recordPanel__when_the_record_has_a_bottom_line__then_it_shows_once_in_a_summary_block_right_under_the_state', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  // An escalation, whose rail lists every field it does not hide.
  const record = reply('escalation', { bottom_line: BOTTOM_LINE }, { mentions: [NAMED_DECISION] });

  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS }, global: { plugins: [router] } });
  const underState = wrapper.get('h1 + div + *').element;
  const linked = wrapper.findAll(`${SUMMARY_BLOCK} a`).map((link) => link.attributes('href'));

  expect([underState.matches(SUMMARY_BLOCK), underState.textContent, wrapper.text().split(BOTTOM_LINE).length - 1, linked])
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

test('recordPanel__when_a_record_is_drawn__then_details_is_closed_and_holds_all_it_says_and_the_next_record_s_is_closed_too', async () => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const sections = ['Context', 'Question', 'Options the team sees', 'What the team would do', 'Already checked'].map((name) => ({ name, text: `${name}: text` }));
  const record = reply('question', { bottom_line: BOTTOM_LINE }, { brief: SHOWN_BRIEF, prs: [12], sections, mentions: [NAMED_DECISION],
    acceptance_mentions: [{ id: 'AC-BIL-9108', task: 'BIL-9109' }], related: [relatedRecord('evidence', 'EV-billing-9107', null)] });
  const others = [{ name: 'Held answer D-L-9002', text: 'Ship on Mondays.', source: reply('decision', {}, { id: 'D-L-9002' }) }];
  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS, others }, global: { plugins: [router] } });
  const details = wrapper.get<HTMLDetailsElement>('details');
  const opensClosed = !details.element.open;
  const held = [...sections.map((section) => section.text), 'Held answer D-L-9002', 'Ship on Mondays.', SHOWN_LINE, '#12', 'EV-billing-9107',
    `${NAMED_DECISION.id}, AC-BIL-9108`];
  const missing = held.filter((text) => !details.text().includes(text));

  details.element.open = true;
  await wrapper.setProps({ reply: reply('question', {}, { id: 'Q-billing-9110' }) });

  expect([opensClosed, missing, wrapper.get<HTMLDetailsElement>('details').element.open]).toEqual([true, [], false]);
});

const STATEMENT = 'Archive paid invoices after a year.';

// Its title or, when it writes none, its whole statement is the heading.
test.each<[string, RecordReply, readonly string[]]>([
  ['in force', reply('decision', {}, { status: 'active', title: 'Old invoices', statement: STATEMENT, sections: [{ name: 'Question', text: 'When?' }, { name: 'Decision', text: STATEMENT }] }),
    ['Decision']],
  ['waiting for review, so the block shows its statement', reply('decision', {}, { status: 'pending-review', title: 'Old invoices', statement: STATEMENT,
    sections: [{ name: 'Decision', text: STATEMENT }] }), []],
  ['one whose heading is its statement', reply('decision', {}, { status: 'active', statement: STATEMENT, sections: [{ name: 'Decision', text: STATEMENT }] }), []],
])('recordPanel__when_a_decision_with_no_summary_is_%s__then_its_statement_is_opened_only_where_nothing_else_shows_it', async (_case, record, opened) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');

  const wrapper = mount(RecordPanel, { props: { reply: record, linking: NO_PR_LINKS }, global: { plugins: [router] } });

  expect(wrapper.findAll('h3').filter((heading) => heading.element.closest('details') === null).map((heading) => heading.text())).toEqual(opened);
});
