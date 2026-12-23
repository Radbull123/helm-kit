// @vitest-environment node
import { expect, test } from 'vitest';
import type { AnswerReply, RecordReply } from '../api/resources';
import { answerLine, factsOf, givenAnswerOf, textSectionsOf, type FactRow, type TextSection } from './recordFacts';
import { checklistRow, reply } from './replyFixtures';

const PROVENANCE = { source: 'chat 2026-03-01', recorded_by: 'claude-code' };
const QUESTION_FIELDS = { place: 'processing', priority: 'P1', blocking: 'true', category: 'domain', from: 'lead', to: 'owner',
  feature: 'BIL-901', tags: ['numbering', 'invoices'], ...PROVENANCE };
const ASKED = '2026-03-01T09:00:00Z';
const REVISED = '2026-03-04T09:00:00Z';
const QUESTION_ROWS: readonly FactRow[] = [
  { name: 'Where', text: 'claimed by Helm' }, { name: 'Blocks work', text: 'true' }, { name: 'Category', text: 'domain' },
  { name: 'From → to', text: 'lead → owner' }, { name: 'Task', text: 'BIL-901' }, { name: 'Tags', text: 'numbering, invoices' },
  { name: 'Asked', text: ASKED },
];

test.each<[string, RecordReply, readonly FactRow[]]>([
  ['a task', reply('task', { iteration: 'I1', iteration_goal: 'Yearly numbers', priority: 2, depends_on: [], passes_review: false,
    legacy_ids: ['OLD-1'], ...PROVENANCE }),
  [{ name: 'Iteration', text: 'I1' }, { name: 'Iteration goal', text: 'Yearly numbers' }, { name: 'Review passed', text: 'false' },
    { name: 'Old ids', text: 'OLD-1' }]],
  ['a question', reply('question', QUESTION_FIELDS, { created_at: ASKED, recorded_at: REVISED }), QUESTION_ROWS],
  ['a decision', reply('decision', { decided_by: 'human:owner', category: 'domain', question: 'Q-billing-9001', precedents: [],
    supersedes: '', superseded_by: 'D-T-9002', ...PROVENANCE }, { recorded_at: '2026-03-02T10:15:00Z' }),
  [{ name: 'Decided by', text: 'human:owner' }, { name: 'Category', text: 'domain' }, { name: 'Question', text: 'Q-billing-9001' },
    { name: 'Replaced by', text: 'D-T-9002' }, { name: 'Recorded', text: '2026-03-02T10:15:00Z' }]],
  ['an escalation', reply('escalation', { id: 'E-9001', status: 'open', question: 'Q-billing-9001', ...PROVENANCE },
    { recorded_at: '2026-03-01T12:00:00Z' }),
  [{ name: 'question', text: 'Q-billing-9001' }, { name: 'Recorded', text: '2026-03-01T12:00:00Z' }]],
  ['an evidence record', reply('evidence', { id: 'EV-billing-9001', feature: 'BIL-901', criterion: 'Every invoice carries a yearly number',
    result: 'pass', provenance: 'review', legacy_ids: [], ...PROVENANCE }, { recorded_at: '2026-03-03T08:00:00Z' }),
  [{ name: 'feature', text: 'BIL-901' }, { name: 'criterion', text: 'Every invoice carries a yearly number' },
    { name: 'result', text: 'pass' }, { name: 'Recorded', text: '2026-03-03T08:00:00Z' }]],
  ['an action', reply('action', { id: 'A-billing-9001', kind: 'deploy', target: 'staging', status: 'succeeded', ...PROVENANCE }),
  [{ name: 'kind', text: 'deploy' }, { name: 'target', text: 'staging' }]],
])('factsOf__when_the_record_is_%s__then_its_own_fields_show_under_main_s_labels_in_order', (_case, record, rows) => {
  expect(factsOf(record)).toEqual(rows);
});

test.each<[string, RecordReply, readonly TextSection[]]>([
  ['a task with acceptance', reply('task', { acceptance: ['A', 'B'] }), [{ name: 'Done when', text: '• A\n• B' }]],
  ['a checklist row for every item', reply('task', { acceptance: ['A', 'B'] }, { checklist: [checklistRow('AC-1'), checklistRow('AC-2')] }), []],
  ['a waiting row beside a row for every item', reply('task', { acceptance: ['A', 'B'] },
    { checklist: [checklistRow('AC-1'), checklistRow('AC-2'), checklistRow('AC-3', { state: null })] }), []],
  ['checklist rows for some items', reply('task', { acceptance: ['A', 'B'] }, { checklist: [checklistRow('AC-1')] }),
    [{ name: 'Done when', text: '• A\n• B' }]],
  ['a section with no name', reply('decision', {}, { sections: [{ name: null, text: 'Pre' }, { name: 'Why', text: 'W' }] }),
    [{ name: 'Text', text: 'Pre' }, { name: 'Why', text: 'W' }]],
  ['a section that reads none', reply('decision', {}, { sections: [{ name: 'Alternatives', text: ' None ' }] }), []],
])('textSectionsOf__when_the_record_holds_%s__then_its_sections_read_as_main_s_did', (_case, record, sections) => {
  expect(textSectionsOf(record)).toEqual(sections);
});

test.each<[string, AnswerReply, string]>([
  ['every part', { decision: 'D-T-9001', replaced: 'D-T-9000', answered_by: 'human:owner', answered_at: '2026-03-02T10:00:00Z', text: 'x' },
    'D-T-9001 · replaces D-T-9000 · human:owner · 2026-03-02T10:00:00Z'],
  ['only its decision', { decision: 'D-T-9001', replaced: null, answered_by: null, answered_at: null, text: 'x' }, 'D-T-9001'],
])('answerLine__when_the_answer_has_%s__then_only_its_parts_are_joined', (_case, answer, line) => {
  expect(answerLine(answer)).toBe(line);
});

const ANSWER: AnswerReply = { decision: 'D-T-9001', replaced: null, answered_by: null, answered_at: null, text: 'By email.' };

test.each<[string, RecordReply, ReturnType<typeof givenAnswerOf>]>([
  ['an answered question', reply('question', {}, { answer: ANSWER }), { line: 'D-T-9001', text: 'By email.' }],
  ['a closed escalation', reply('escalation', { decision: 'D-T-9002' }, { status: 'closed', sections: [{ name: "Owner's answer", text: 'D-T-9002: Use the reserve.' }] }),
    { line: 'D-T-9002', text: 'D-T-9002: Use the reserve.' }],
  ['an open escalation', reply('escalation', {}, { status: 'open', sections: [{ name: "Owner's answer", text: '_Open._' }] }), null],
])('givenAnswerOf__when_the_record_is_%s__then_only_an_answer_it_already_has_is_given', (_case, record, given) => {
  expect(givenAnswerOf(record)).toEqual(given);
});
