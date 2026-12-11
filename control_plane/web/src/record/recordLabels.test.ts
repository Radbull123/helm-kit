// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { textSectionsOf, type TextSection } from './recordFacts';
import { createdDay, labelsOf, retiredAcceptanceOf, retiredLine, stateOf, type RecordLabel } from './recordLabels';
import { reply, RETIRED_MARK } from './replyFixtures';

const BLOCKS: RecordLabel = { text: 'blocks', hue: 'red' };
const NUMBERING: RecordLabel = { text: 'numbering', hue: 'plain' };
const INVOICES: RecordLabel = { text: 'invoices', hue: 'plain' };
const MAJOR: RecordLabel = { text: 'major', hue: 'purple' };
const OAUTH2: RecordLabel = { text: 'oauth2', hue: 'plain' };
const CONTROL_PLANE: RecordLabel = { text: 'control-plane', hue: 'plain' };
const BILLING: RecordLabel = { text: 'billing', hue: 'plain' };

test.each<[string, RecordReply, readonly RecordLabel[]]>([
  ['blocking written "true" and two tags', reply('question', { blocking: 'true', tags: ['numbering', 'invoices'] }), [BLOCKS, NUMBERING, INVOICES]],
  ['blocking written "false" and no tags', reply('question', { blocking: 'false' }), []],
  ['no blocking and tags written as one text', reply('question', { tags: 'numbering, invoices' }), [NUMBERING, INVOICES]],
  ['neither', reply('decision', {}), []],
  ['a decision with blocking written "true"', reply('decision', { blocking: 'true' }), []],
  ['a task with two labels and severity major', reply('task', { labels: ['oauth2', 'control-plane'], severity: 'major' }), [MAJOR, OAUTH2, CONTROL_PLANE]],
  ['a task with neither labels nor severity', reply('task', { labels: null, severity: null }), []],
  ['a task with a severity no hue names', reply('task', { severity: 'blocker' }), [{ text: 'blocker', hue: 'plain' }]],
  ['a task with a severity named like an inherited object key', reply('task', { severity: 'constructor' }), [{ text: 'constructor', hue: 'plain' }]],
  ['a task with labels written as one text', reply('task', { labels: 'oauth2, billing' }), [OAUTH2, BILLING]],
  ['a question with a severity written', reply('question', { severity: 'major', tags: ['invoices'] }), [INVOICES]],
])('labelsOf__when_the_record_holds_%s__then_its_labels_are_read_as_written', (_case, record, labels) => {
  expect(labelsOf(record)).toEqual(labels);
});

test.each<[string, string | null, string]>([
  ['a timestamp with an offset past midnight UTC', '2026-03-02T23:30:00-05:00', '2026-03-03'],
  ['a bare date', '2026-03-02', '2026-03-02'],
  ['a timestamp with no zone', '2026-03-02T10:00:00', '2026-03-02'],
  ['nothing', null, ''],
  ['text that is no date', 'not a date', ''],
  ['a timestamp with an offset written without a colon', '2026-03-02T23:30:00-0500', '2026-03-03'],
  ['a date followed by other text', '2026-03-02xyz', ''],
  ['a date no calendar has', '2026-13-45', ''],
])('createdDay__when_created_at_is_%s__then_it_is_main_s_utc_day', (_case, createdAt, day) => {
  expect(createdDay(createdAt)).toBe(day);
});

test.each<[string, RecordReply, string]>([
  ['a status', reply('decision', { result: 'pass' }, { status: 'active' }), 'active'],
  ['no status and a result', reply('evidence', { result: 'pass' }), 'pass'],
  ['neither', reply('evidence', {}), ''],
])('stateOf__when_the_record_has_%s__then_the_pill_shows_its_status_else_its_result', (_case, record, state) => {
  expect(stateOf(record)).toBe(state);
});

test.each<[string, Readonly<Record<string, unknown>>, readonly string[], readonly string[]]>([
  ['all four parts', RETIRED_MARK, ['stale', '2026-12-10', 'claude-code', 'D-T-9001'], []],
  ['a reason and an unreadable time', { retired_reason: 'stale', retired_at: 'not a time' }, ['stale'], ['not a time', 'null', 'undefined']],
])('retiredLine__when_the_mark_holds_%s__then_it_starts_with_retired_and_names_each_part_it_holds', (_case, mark, present, absent) => {
  const line = retiredLine(mark);
  expect(line.startsWith('retired')).toBe(true);
  for (const part of present) expect(line).toContain(part);
  for (const part of absent) expect(line).not.toContain(part);
});

const ITEMS = ['AC-billing-1: Every invoice carries a number', 'AC-billing-2: Every invoice names its payer'];
const LIVE_ITEM_1 = { name: 'Done when', text: `• ${ITEMS[0]}` };
const BOTH_LIVE = { name: 'Done when', text: `• ${ITEMS[0]}\n• ${ITEMS[1]}` };

test.each<[string, Readonly<Record<string, unknown>>, readonly TextSection[], readonly string[]]>([
  ['one of two items', { retired_acceptance: { 'AC-billing-2': RETIRED_MARK } }, [LIVE_ITEM_1], ['AC-billing-2', 'stale']],
  ['an id the task does not hold', { retired_acceptance: { 'AC-billing-9': RETIRED_MARK } }, [BOTH_LIVE], []],
  ['a map that is a string', { retired_acceptance: 'AC-billing-2' }, [BOTH_LIVE], []],
  ['an entry that holds no value', { retired_acceptance: { 'AC-billing-2': {} } }, [BOTH_LIVE], []],
  ['every item', { retired_acceptance: { 'AC-billing-1': RETIRED_MARK, 'AC-billing-2': RETIRED_MARK } }, [], ['AC-billing-1', 'AC-billing-2', 'stale']],
])('acceptanceSections__when_a_task_retired_%s__then_it_is_listed_under_retired_acceptance_with_its_mark_never_under_done_when',
  (_case, fields, doneWhen, retiredParts) => {
    const task = reply('task', { acceptance: ITEMS, ...fields });
    const retired = retiredAcceptanceOf(task);
    expect(textSectionsOf(task)).toEqual(doneWhen);
    expect(retired.map((section) => section.name)).toEqual(retiredParts.length === 0 ? [] : ['Retired acceptance']);
    for (const part of retiredParts) expect(retired[0]?.text).toContain(part);
  });

test('acceptanceSections__when_an_item_has_no_id_prefix_and_the_map_has_a_key_like_it__then_the_item_stays_under_done_when', () => {
  const task = reply('task', { acceptance: ['Every invoice carries a number'], retired_acceptance: { 'AC-billing-1': RETIRED_MARK } });
  expect([textSectionsOf(task), retiredAcceptanceOf(task)]).toEqual([[{ name: 'Done when', text: '• Every invoice carries a number' }], []]);
});
