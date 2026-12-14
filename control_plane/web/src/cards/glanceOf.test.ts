// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import type { CardTarget } from '../paths';
import { reply } from '../record/replyFixtures';
import { NO_PR_LINKS, partsOf } from '../record/recordParts';
import { glanceOf } from './glanceOf';

const TASK_ITEMS = ['AC-billing-1: Every invoice carries a yearly number', 'AC-billing-2: Every invoice names its sender'];
const TASK = reply('task', { acceptance: TASK_ITEMS }, { title: 'Number invoices per year' });
const WHY = { name: 'Why', text: 'The tax office asks for it.' };

test.each<[string, RecordReply, string, CardTarget?]>([
  ['a task', TASK, 'AC-billing-1: Every invoice carries a yearly number'],
  ['a question', reply('question', {}, { title: 'How are invoices numbered?', sections: [
    { name: 'Context', text: 'The tax office asks for one series.' }, { name: 'Question', text: 'Per year or per customer?' }] }),
  'Per year or per customer?'],
  ['an escalation with no question section', reply('escalation', {}, { title: 'Which year starts the count?',
    sections: [{ name: 'Recommendation', text: 'Start counting in 2026.' }] }), 'Start counting in 2026.'],
  ['a decision', reply('decision', {}, { title: 'Invoices are numbered per year', statement: 'Number invoices per calendar year.',
    sections: [{ name: 'Decision', text: 'Number invoices per calendar year.' }, WHY] }), 'Number invoices per calendar year.'],
  ['a decision with no title', reply('decision', {}, { title: null, statement: 'Number invoices\nper  calendar year.',
    sections: [{ name: 'Decision', text: 'Number invoices\nper  calendar year.' }, WHY] }), 'The tax office asks for it.'],
  ['evidence', reply('evidence', { criterion: 'Every invoice carries a yearly number', result: 'pass', checker: 'the build lead',
    why: 'seen on three invoices' }, { recorded_at: '2026-03-03T08:00:00Z' }), 'pass · the build lead · 2026-03-03 · seen on three invoices'],
  ['an action', reply('action', { kind: 'deploy', target: 'staging', why: 'the release asked for it' },
    { status: 'succeeded', recorded_at: '2026-03-04T08:00:00Z' }), 'succeeded · 2026-03-04 · the release asked for it'],
  ['an acceptance item', TASK, 'Every invoice names its sender', { kind: 'acceptance', id: 'AC-billing-2', task: TASK.id }],
  ['a task with no acceptance', reply('task', {}, { title: 'Number invoices per year' }), ''],
])('glanceOf__when_built_for_%s__then_its_description_is_the_first_source_that_says_more_than_the_title', (_case, found, description, target) => {
  const glance = glanceOf(target ?? { kind: found.kind, id: found.id }, found, undefined);

  expect(glance.state === 'found' ? glance.card.description : glance.state).toBe(description);
});

test.each<[string, CardTarget]>([
  ['a record', { kind: 'task', id: TASK.id }],
  ['an acceptance item', { kind: 'acceptance', id: 'AC-billing-1', task: TASK.id }],
])('glanceOf__when_built_for_%s__then_its_card_has_no_context_chips_foot_or_priority', (_case, target) => {
  const glance = glanceOf(target, TASK, undefined);

  const card = glance.state === 'found' ? glance.card : undefined;

  expect({ state: glance.state, context: card?.context, chips: card?.chips, foot: card?.foot, priority: card?.priority }).toEqual({
    state: 'found', context: '', chips: [], foot: '', priority: null,
  });
});

test('glanceOf__when_built_for_a_settled_action__then_its_description_links_the_action_that_settled_it', () => {
  const settled = reply('action', { kind: 'deploy', target: 'staging', why: 'the release asked for it' },
    { status: 'succeeded', recorded_at: '2026-03-04T08:00:00Z', settled_by: { kind: 'action', id: 'A-billing-9102' } });

  const glance = glanceOf({ kind: settled.kind, id: settled.id }, settled, undefined);
  const card = glance.state === 'found' ? glance.card : undefined;
  const description = card?.description ?? '';

  expect({
    description,
    linked: card === undefined ? [] : partsOf(description, card.named, NO_PR_LINKS).flatMap((part) => (part.kind === 'record' ? [part.ref] : [])),
  }).toEqual({
    description: 'succeeded · settled by A-billing-9102 · 2026-03-04 · the release asked for it',
    linked: [{ kind: 'action', id: 'A-billing-9102' }],
  });
});
