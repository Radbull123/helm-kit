// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordKind, RecordReply, RelatedRecord } from '../api/resources';
import { relatedRecord, reply, RETIRED_MARK } from '../record/replyFixtures';
import { decisionCard, taskCard, type CardChip, type CardModel } from './cardOf';

const CREATED_AT = '2026-02-01T08:00:00Z';

function related(relation: RelatedRecord['relation'], id: string, kind: RecordKind, status: string): RelatedRecord {
  return { ...relatedRecord(relation, id, null), kind, status };
}

test.each<[string, RecordReply, string]>([
  ['no related record', reply('task', {}, { created_at: CREATED_AT }), 'Created 2026-02-01'],
  ['one decision and one open question', reply('task', {}, { created_at: CREATED_AT, related: [
    related('decisions', 'D-L-9001', 'decision', 'pending-review'), related('questions', 'Q-billing-9001', 'question', 'open')] }),
  'Created 2026-02-01 · 1 decision · 1 open question'],
  ['two decisions and questions open, partial and answered', reply('task', {}, { created_at: CREATED_AT, related: [
    related('decisions', 'D-L-9001', 'decision', 'pending-review'), related('decisions', 'D-T-9001', 'decision', 'active'),
    related('questions', 'Q-billing-9001', 'question', 'open'), related('questions', 'Q-billing-9002', 'question', 'partial'),
    related('questions', 'Q-billing-9003', 'question', 'answered')] }),
  'Created 2026-02-01 · 2 decisions · 2 open questions'],
  ['one live and one retired decision, one live and one retired open question', reply('task', {}, { created_at: CREATED_AT, related: [
    related('decisions', 'D-L-9001', 'decision', 'active'), { ...related('decisions', 'D-L-9005', 'decision', 'active'), fields: RETIRED_MARK },
    related('questions', 'Q-billing-9001', 'question', 'open'), { ...related('questions', 'Q-billing-9006', 'question', 'open'), fields: RETIRED_MARK }] }),
  'Created 2026-02-01 · 1 decision · 1 open question'],
  ['no created day and one decision', reply('task', {}, { related: [related('decisions', 'D-L-9001', 'decision', 'active')] }), '1 decision'],
])('taskCard__when_the_task_has_%s__then_its_foot_names_each_count_leaving_out_a_zero', (_case, task, foot) => {
  expect(taskCard(task).foot).toBe(foot);
});

test.each<[string, CardModel, readonly CardChip[]]>([
  ['a task in an iteration', taskCard(reply('task', { iteration: 'I1' }, { status: 'pending' })), [{ kind: 'pill', text: 'pending' }]],
  ['a task carrying a retired mark', taskCard(reply('task', { ...RETIRED_MARK, iteration: 'I1' }, { status: 'done' })),
    [{ kind: 'pill', text: 'done' }, { kind: 'pill', text: 'retired' }]],
  ['a task in an iteration named retired and no mark', taskCard(reply('task', { iteration: 'retired' }, { status: 'done' })),
    [{ kind: 'pill', text: 'done' }]],
  ['a labelled task with a severity', taskCard(reply('task', { labels: ['oauth2'], severity: 'critical' }, { status: 'pending' })),
    [{ kind: 'pill', text: 'pending' }, { kind: 'label', text: 'critical', hue: 'red' }, { kind: 'label', text: 'oauth2', hue: 'plain' }]],
  ['a retired labelled task', taskCard(reply('task', { ...RETIRED_MARK, labels: ['oauth2'] }, { status: 'done' })),
    [{ kind: 'pill', text: 'done' }, { kind: 'pill', text: 'retired' }, { kind: 'label', text: 'oauth2', hue: 'plain' }]],
  ['a retired decision', decisionCard(reply('decision', RETIRED_MARK, { status: 'active' })),
    [{ kind: 'pill', text: 'active' }, { kind: 'pill', text: 'retired' }]],
  ['a decision with tags', decisionCard(reply('decision', { tags: 'billing, Owner' }, { status: 'active' })),
    [{ kind: 'pill', text: 'active' }, { kind: 'label', text: 'billing', hue: 'plain' }, { kind: 'label', text: 'Owner', hue: 'plain' }]],
])('cardChips__when_the_card_is_%s__then_its_chips_are_its_state_then_retired_then_its_record_s_labels', (_case, card, chips) => {
  expect(card.chips).toEqual(chips);
});

test.each<[string, RecordReply, string]>([
  ['a decided_by', reply('decision', { decided_by: 'human:owner' }), 'Decided by human:owner'],
  ['no decided_by', reply('decision', {}), 'Decided by unknown'],
])('decisionCard__when_the_decision_has_%s__then_its_context_names_who_decided_else_unknown', (_case, decision, context) => {
  expect(decisionCard(decision).context).toBe(context);
});

test.each<[string, RecordReply, string]>([
  ['a created day and a question', reply('decision', { question: 'Q-billing-9003' }, { created_at: CREATED_AT }),
    'Recorded 2026-02-01 · question Q-billing-9003'],
  ['neither a created day nor a question', reply('decision', {}), ''],
])('decisionCard__when_the_decision_has_%s__then_its_foot_names_the_day_and_the_question_it_has', (_case, decision, foot) => {
  expect(decisionCard(decision).foot).toBe(foot);
});

test.each<[string, RecordReply, string]>([
  ['in iteration I1', reply('task', { iteration: 'I1' }), 'In I1'],
  ['in no iteration', reply('task', {}), ''],
])('taskCard__when_the_task_is_%s__then_its_context_names_the_iteration_else_nothing', (_case, task, context) => {
  expect(taskCard(task).context).toBe(context);
});

test.each<[string, RecordReply, string | null]>([
  ['P1', reply('task', { priority: 'P1' }), 'P1'],
  ['P7', reply('task', { priority: 'P7' }), null],
  ['the number 2', reply('task', { priority: 2 }), null],
])('taskCard__when_the_task_has_priority_%s__then_the_badge_shows_P0_to_P3_and_nothing_else', (_case, task, priority) => {
  expect(taskCard(task).priority).toBe(priority);
});

test.each<[string, CardModel]>([
  ['a task', taskCard(reply('task', RETIRED_MARK, { created_at: CREATED_AT }))],
  ['a decision', decisionCard(reply('decision', RETIRED_MARK, { created_at: CREATED_AT }))],
])('cardFoot__when_the_record_is_retired_%s__then_its_foot_leads_with_its_mark_line', (_case, card) => {
  const [lead = ''] = card.foot.split(' · ');
  expect(lead.startsWith('retired')).toBe(true);
  for (const part of ['stale', '2026-12-10', 'claude-code', 'D-T-9001']) expect(lead).toContain(part);
});
