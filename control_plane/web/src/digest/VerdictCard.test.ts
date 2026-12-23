// The verdict cards of one digest day, on the page that reads it: which decisions have one, what each says, and what a written verdict
// leaves on screen. The form inside a card has its own tests; test_digest_screen.py crosses the real door and the real CLI.
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import example from '../../../../kit/tests/fixtures/digest_day_view.json?raw';
import type { PreviewReply, ReplyTargetReply } from '../api/owner';
import type { DigestDayView } from '../api/resources';
import {
  heldReply, LOCKED, NO_ANSWER, NOT_FOUND, ok, OWNER_PLACE, press, refusedFor, screenSetup, scriptApi, UNLOCKED, WRITES_ON, WRITTEN_CHANGE, type ScriptedReply,
} from '../owner/screenRuns';
import DigestScreen from '../screens/DigestScreen.vue';

enableAutoUnmount(afterEach);
afterEach(() => vi.restoreAllMocks());

const DAY: DigestDayView = JSON.parse(example);
const DAY_READ = 'GET /api/digests/{day}';
const TARGET_READ = 'GET /api/owner/targets/{record_id}';
const FIRST_ID = 'D-CTO-9001';
const FIRST_LINE = 'Helm chose yearly numbers, from your rule on receipts.';
const STATEMENT = 'Number the invoices from 1 again each January.';  // the decision's own words, which its card does not show
const FIRST_SOURCE = 'D-CTO-9001 · answers Q-billing-9001 · from your precedent D-T-9001';
const MARKER = '[inferred: D-T-9001]';
const SECOND = { id: 'D-CTO-9002', title: 'Keep receipts for a year', line: 'Helm chose one year.', question: null, precedents: [], marker: null };
const WORDS = 'Two years.';
const TARGET = ok({ type: 'decision', id: FIRST_ID, bound_id: FIRST_ID, bound_kind: 'decision', bound_section: 'Decision', bound_text: STATEMENT,
  rec_tag: 'rec:dd0a9124', digest_day: DAY.day, recommends: true, verdict: true } satisfies ReplyTargetReply);
const PREVIEWED = ok({ result: { ...WRITTEN_CHANGE, status: 'preview', preview: { statement: WORDS, answer: '', bottom_line: '', files: [], source: '' } }, confirm: 'a-confirm-token' } satisfies PreviewReply);

async function openDay(waiting: DigestDayView['waiting'], scripted: Readonly<Record<string, ScriptedReply>> = {}) {
  const replies: Record<string, ScriptedReply> = {
    'GET /api/digests': ok({ items: [] }), [DAY_READ]: ok({ ...DAY, waiting }), 'GET /api/access': WRITES_ON, 'GET /api/owner/session': UNLOCKED,
    [TARGET_READ]: TARGET, 'POST /api/owner/previews': PREVIEWED, 'POST /api/owner/writes': ok(WRITTEN_CHANGE), ...scripted,
  };
  scriptApi(replies);
  const { global } = await screenSetup(`/digest/${DAY.day}`, OWNER_PLACE);
  const page = mount(DigestScreen, { global });
  await vi.waitFor(() => expect(page.find('h1').exists()).toBe(true));
  await flushPromises();
  return { page, replies, cardOf: (id: string) => page.get(`article[aria-label="${id}"]`) };
}

test.each<[string, DigestDayView['waiting'], readonly (readonly string[])[]]>([
  ['two decisions wait', [...DAY.waiting, SECOND], [['Number invoices per year', MARKER, FIRST_LINE, FIRST_SOURCE], [SECOND.title, SECOND.line, SECOND.id]]],
  ['none waits', [], []],
  ['a title is missing or is the plain line itself', [...DAY.waiting.map((decision) => ({ ...decision, title: decision.line })), { ...SECOND, title: null }],
    [[FIRST_LINE, MARKER, FIRST_SOURCE], [SECOND.line, SECOND.id]]],
])('verdictCard__when_%s__then_each_waiting_decision_is_one_card', async (_case, waiting, shown) => {
  const { page } = await openDay(waiting, { [TARGET_READ]: heldReply(TARGET).reply });  // never let go: the cards hold no form yet

  const cards = page.findAll('article').map((card) => card.findAll('*').filter((part) => part.element.childElementCount === 0).map((part) => part.text()));

  expect([cards, page.text().includes('Needs your verdict')]).toEqual([shown, waiting.length > 0]);
});

test.each<[string, Readonly<Record<string, ScriptedReply>>, string]>([
  ['the owner is signed out', { 'GET /api/owner/session': LOCKED }, 'Locked. Unlock to answer here.'],
  ['its decision was settled elsewhere', { [TARGET_READ]: NOT_FOUND }, 'This decision no longer waits for your verdict.'],
])('verdictCard__when_%s__then_it_says_why_and_shows_no_button', async (_case, scripted, says) => {
  const { cardOf } = await openDay(DAY.waiting, scripted);

  expect([cardOf(FIRST_ID).text(), cardOf(FIRST_ID).findAll('button').length]).toEqual([expect.stringContaining(says), 0]);
});

test.each<[string, readonly string[]]>([['✓ ok', []], ['✕ no, the answer is…', ['Preview']], ['Narrow it…', ['Preview']]])(
  'verdictCard__when_%s_is_previewed__then_the_confirm_step_shows_the_statement_the_verdict_binds_to', async (button, preview) => {
  const { cardOf } = await openDay(DAY.waiting);
  await press(cardOf(FIRST_ID), button);
  for (const box of cardOf(FIRST_ID).findAll('textarea')) await box.setValue(WORDS);  // ok opens none

  await press(cardOf(FIRST_ID), ...preview);

  expect(cardOf(FIRST_ID).get('dl').text()).toContain(STATEMENT);
});

test.each([['written', ok(WRITTEN_CHANGE), 'Recorded'], ['not answered', NO_ANSWER, 'Outcome unknown']])(
  'verdictCard__when_a_verdict_is_%s_and_the_reads_after_it_hang__then_only_its_own_card_changes', async (_case, answer, says) => {
  const { page, replies, cardOf } = await openDay([...DAY.waiting, SECOND], { 'POST /api/owner/writes': answer });
  const dayAgain = heldReply(ok({ ...DAY, waiting: [SECOND] }));
  for (const route of Object.keys(replies).filter((name) => name.startsWith('GET '))) replies[route] = heldReply(ok({})).reply;  // never let go
  replies[DAY_READ] = dayAgain.reply;

  await press(cardOf(FIRST_ID), '✓ ok', 'Record it');
  const outcome = cardOf(FIRST_ID).text();
  await press(cardOf(SECOND.id), 'Narrow it…');
  await cardOf(SECOND.id).get('textarea').setValue(WORDS);
  dayAgain.release();
  await vi.waitFor(() => expect(page.findAll('article')).toHaveLength(1));

  expect([outcome.includes(says), cardOf(SECOND.id).get('textarea').element.value]).toEqual([true, WORDS]);
});

test.each<[string, DigestDayView['waiting'], string, string]>([
  ['no longer waits', [], 'Needs your verdict', FIRST_LINE],
  ['waits with a new line', DAY.waiting.map((decision) => ({ ...decision, line: 'Helm chose monthly numbers.' })), 'Needs your verdict1', 'Helm chose monthly numbers.'],
])('verdictCard__when_a_verdict_is_refused_and_its_decision_%s__then_its_card_keeps_the_refusal_and_the_words_under_the_day_s_own_line', async (_case, waiting, heading, line) => {
  const { page, replies, cardOf } = await openDay([...DAY.waiting, SECOND], { 'POST /api/owner/writes': refusedFor(409, 'cli', 'D-CTO-9001 is active') });
  await press(cardOf(FIRST_ID), '✕ no, the answer is…');
  await cardOf(FIRST_ID).get('textarea').setValue(WORDS);
  await press(cardOf(FIRST_ID), 'Preview', 'Record it');
  Object.assign(replies, { 'POST /api/owner/writes': ok(WRITTEN_CHANGE), [DAY_READ]: ok({ ...DAY, waiting }) });

  await press(cardOf(SECOND.id), '✓ ok', 'Record it');  // written, so the page is read again

  await vi.waitFor(() => expect(page.findAll('article')).toHaveLength(1));
  const said = [line, 'D-CTO-9001 is active. Nothing was written.', WORDS];
  expect([page.get('section h2').text(), said.filter((words) => cardOf(FIRST_ID).text().includes(words))]).toEqual([heading, said]);
});
