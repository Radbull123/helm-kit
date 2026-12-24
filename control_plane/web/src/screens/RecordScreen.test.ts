// The record page as the owner meets it: its parts in one order; and a task's status changed in place, where a refusal that finds the
// task moved on makes the page read it again.
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { ReplyTargetReply } from '../api/owner';
import type { RecordReply, ThreadPage } from '../api/resources';
import { buttonNamed, LOCKED, ok, OWNER_PLACE, screenSetup, scriptApi, UNLOCKED, WRITES_ON, type ScriptedReply } from '../owner/screenRuns';
import { RECORD_COLLECTIONS } from '../paths';
import { checklistRow, reply } from '../record/replyFixtures';
import RecordScreen from './RecordScreen.vue';

enableAutoUnmount(afterEach);

const TASK_READ = 'GET /api/tasks/{record_id}';
const CHANGES = 'POST /api/owner/changes';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const NO_THREAD = ok({ total: 0, entries: [], older: null } satisfies ThreadPage);
const MOVED = ok({ total: 1, entries: [{ id: 'e1', at: '2026-12-21T10:14:26Z', author: { kind: 'session', label: 'claude-code · 0a1b2c3d' },
  entry_kind: 'status', text: 'in_progress → blocked' }], older: null } satisfies ThreadPage);
const TRIGGER = 'button[aria-haspopup="dialog"]';
const IN_PROGRESS = reply('task', {}, { id: 'BIL-9201', module: 'billing', status: 'in_progress' });
const BLOCKED = reply('task', {}, { id: 'BIL-9201', module: 'billing', status: 'blocked' });
const STALE: ScriptedReply = { status: 409, body: { type: 'about:blank', title: 'Conflict', status: 409, reason: 'cli', refusal: 'stale',
  current_status: 'blocked', detail: 'x' } };

afterEach(() => {
  vi.restoreAllMocks();
});

test('recordScreen__when_a_stale_move_settles__then_the_task_is_read_again_with_its_history', async () => {
  const replies: Record<string, ScriptedReply> = {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': UNLOCKED, [TASK_READ]: ok(IN_PROGRESS), [CHANGES]: STALE, [THREAD_READ]: NO_THREAD,
  };
  scriptApi(replies);
  const { global } = await screenSetup('/tasks/BIL-9201', OWNER_PLACE);
  const screen = mount(RecordScreen, { props: { collection: 'tasks', id: 'BIL-9201' }, global, attachTo: document.body });
  await vi.waitFor(() => expect(screen.find(TRIGGER).exists()).toBe(true));
  Object.assign(replies, { [TASK_READ]: ok(BLOCKED), [THREAD_READ]: MOVED });  // the task moved on: the next reads find it blocked, and the line that says so

  await screen.find(TRIGGER).trigger('click');
  await buttonNamed(screen, 'done').trigger('click');
  await flushPromises();

  await vi.waitFor(() => expect([screen.find(TRIGGER).text(), screen.get('section[aria-label="Comments"]').text()])
    .toEqual([expect.stringContaining('blocked'), expect.stringContaining('in_progress → blocked')]));
});

const ID = 'X-9001';
const PICK = { name: 'What the team would do', text: 'Send them by email.' };
const ASKED = { name: 'Question', text: 'By email or by post?' };
const OPTIONS = { name: 'Options the team sees', text: '- A. Email.\n- B. Post.' };
const TITLED = { title: 'How invoices are sent' };
const VERDICT = { bottom_line: 'By email, from May.' };
const ANSWER = { decision: 'D-T-9001', replaced: null, answered_by: null, answered_at: null, text: 'By email.' };
const CLOSED_ESCALATION = reply('escalation', { decision: 'D-T-9002' }, { status: 'closed',
  sections: [ASKED, { name: 'Recommendation', text: 'By email.' }, { name: "Owner's answer", text: 'D-T-9002: By post.' }] });
const TARGET = ok({ type: 'owner-question', id: ID, bound_id: ID, bound_kind: 'question', bound_section: PICK.name, bound_text: PICK.text,
  rec_tag: 'rec:4e9a21ef', digest_day: null, recommends: true, verdict: false } satisfies ReplyTargetReply);

/** What stands on the page before Details is opened: the id line, the title, the state row, then each part by its own heading. */
function partsInSight(page: VueWrapper): readonly string[] {
  return page.findAll('div:has(+ h1), h1, h1 + div, [aria-label="Summary"], h2, h3, summary')
    .filter((part) => part.element.matches('summary') || part.element.closest('details') === null)
    .map((part) => part.text());
}

test.each<[string, RecordReply, ScriptedReply, readonly string[]]>([
  ['a question that waits', reply('question', VERDICT, { ...TITLED, status: 'open', sections: [ASKED, OPTIONS, PICK] }), UNLOCKED,
    ['X-9001Question · billing', TITLED.title, 'open', 'SummaryBy email, from May.', "What you decide · team's pick", 'Your answer']],
  ['a question that waits and has no Summary', reply('question', {}, { ...TITLED, status: 'open', sections: [ASKED, OPTIONS, PICK] }), UNLOCKED,
    ['X-9001Question · billing', TITLED.title, 'open', 'Question', "What you decide · team's pick", 'Your answer']],
  ['an answered question', reply('question', VERDICT, { ...TITLED, status: 'answered', sections: [PICK], answer: ANSWER }), LOCKED,
    ['X-9001Question · billing', TITLED.title, 'answered', 'SummaryBy email, from May.', "What you decide · team's pick", 'Answer']],
  ['a finished task', reply('task', VERDICT, { ...TITLED, status: 'done', checklist: [checklistRow('AC-BIL-1')] }), LOCKED,
    ['X-9001Task · billing', TITLED.title, 'done', 'SummaryBy email, from May.', 'Checklist1']],
  ['an old escalation that writes no title', CLOSED_ESCALATION, LOCKED,
    ['X-9001Escalation · billing', ID, 'closed', 'Question', "What you decide · team's pick", 'Answer']],
])('recordScreen__when_it_shows_%s__then_the_parts_it_has_stand_in_the_one_order', async (_case, record, session, parts) => {
  const collection = RECORD_COLLECTIONS[record.kind];
  scriptApi({ 'GET /api/access': WRITES_ON, 'GET /api/owner/session': session, 'GET /api/owner/targets/{record_id}': TARGET, [THREAD_READ]: NO_THREAD,
    'GET /api/waiting/decides/{record_id}': ok({ decides: false }), 'GET /api/settings': ok({ pr_url_base: null, pr_repo_name: '' }),
    [`GET /api/${collection}/{record_id}`]: ok(record) });
  const { global } = await screenSetup(`/${collection}/${ID}`, OWNER_PLACE);

  const page = mount(RecordScreen, { props: { collection, id: ID }, global });

  await vi.waitFor(() => expect(partsInSight(page)).toEqual([...parts, 'Details · full text, ids and sources', 'Comments0']));
});
