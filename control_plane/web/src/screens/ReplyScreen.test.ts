import { mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { CliResult, PreviewReply, ReplyTargetReply } from '../api/owner';
import {
  buttonNamed, CSRF, heldInTheBrowser, LOCKED, NO_ANSWER, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON, type ScriptedReply,
} from '../owner/screenRuns';
import { replyPath } from '../paths';
import { reply } from '../record/replyFixtures';
import ReplyScreen from './ReplyScreen.vue';

const DECISION_ID = 'D-T-9102';
const SHOWN_TAG = 'rec:dd0a9124';
const WORDS = 'Archive them after two years.';
const CYRILLIC_WORDS = 'а'.repeat(1400);  // well inside 2000 characters, and 8,400 bytes once urlencoded (%D0%B0 each)
const CHANGED = 'D-T-9102 changed after the page showed it';
const HAND_OFF = 'harness web is not taking owner writes now, so nothing was sent; start harness web and try again';
const CRASHED = { status: 500, body: { type: 'about:blank', title: 'x', status: 500 } };  // answered, but with no reason: no gate refused it
const STATEMENT = 'Archive paid invoices after a year.';
const CONFIRM = `1796374800.${'a'.repeat(64)}.${'b'.repeat(64)}`;
const PREVIEWS = 'POST /api/owner/previews';
const WRITES = 'POST /api/owner/writes';
const TARGET = ok({
  type: 'decision', id: DECISION_ID, bound_id: DECISION_ID, bound_kind: 'decision', bound_section: 'Decision',
  bound_text: 'Archive after a year.', rec_tag: SHOWN_TAG, digest_day: '2026-11-05', recommends: true, verdict: true,
} satisfies ReplyTargetReply);

function cliResult(fields: Partial<CliResult>): CliResult {
  return { status: 'written', records: [], commits: [], released: [], answered: [], echo: '', reason: '', rec_tag: SHOWN_TAG,
    current_rec_tag: '', preview: null, ...fields };
}

const PREVIEWED = ok({ result: cliResult({ status: 'preview', preview: { statement: STATEMENT, answer: '', files: [`decisions/${DECISION_ID}.md`],
  source: `the owner via control plane; ${SHOWN_TAG}` } }), confirm: CONFIRM } satisfies PreviewReply);
const WRITTEN = ok(cliResult({ commits: ['c0ffee1'], records: [{ step: 'verdict', id: DECISION_ID, commit: 'c0ffee1' }],
  echo: `Recorded via control plane: ${DECISION_ID} = 'ok'` }));

function replies(previewAnswer: ScriptedReply, writeAnswer: ScriptedReply): Record<string, ScriptedReply> {
  return {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': UNLOCKED, 'GET /api/owner/targets/{record_id}': TARGET,
    'GET /api/decisions/{record_id}': ok(reply('decision', {}, { id: DECISION_ID })), [PREVIEWS]: previewAnswer, [WRITES]: writeAnswer,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

test.each<[string, string, ScriptedReply, string]>([
  ['a stale csrf token', WORDS, refusedFor(403, 'csrf'), 'Reload the page'],
  ['an ended login', WORDS, refusedFor(403, 'session'), 'Unlock again'],
  ['a refusal of harness owner', WORDS, refusedFor(409, 'cli', CHANGED), `${CHANGED} Nothing was written.`],
  ['words past the size an owner body may have', CYRILLIC_WORDS, refusedFor(413, 'too large'), 'Shorten your words'],
])('replyScreen__when_the_preview_is_refused_for_%s__then_the_compose_step_says_why', async (_case, typed, answer, says) => {
  const sent = scriptApi(replies(answer, WRITTEN));
  const { global } = await screenSetup(replyPath(DECISION_ID), OWNER_PLACE);
  const screen = mount(ReplyScreen, { props: { id: DECISION_ID }, global });
  await vi.waitFor(() => expect(screen.find('textarea').exists()).toBe(true));

  await screen.get('textarea').setValue(typed);
  await buttonNamed(screen, 'Reject with these words').trigger('click');

  await vi.waitFor(() => expect(screen.find('[role="alert"]').exists()).toBe(true));
  expect([screen.get('[role="alert"]').text(), screen.get('textarea').element.value, sentTo(sent, PREVIEWS)]).toEqual([
    expect.stringContaining(says), typed,
    [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'no', rec_tag: SHOWN_TAG, words: typed, csrf: CSRF }],
  ]);
});

test('replyScreen__when_the_preview_is_refused_because_the_login_ended__then_the_screen_reads_the_login_again_and_says_it_is_locked', async () => {
  const scripted = replies(refusedFor(403, 'session'), WRITTEN);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(replyPath(DECISION_ID), OWNER_PLACE);
  const screen = mount(ReplyScreen, { props: { id: DECISION_ID }, global });
  await vi.waitFor(() => expect(screen.text()).toContain('This decision waits for your approval'));
  scripted['GET /api/owner/session'] = LOCKED;

  await buttonNamed(screen, 'Confirm').trigger('click');

  await vi.waitFor(() => expect(screen.text()).toContain('Locked.'));
  expect(sentTo(sent, 'GET /api/owner/session')).toHaveLength(2);
});

test('replyScreen__when_the_write_is_refused_because_the_login_ended__then_the_screen_reads_the_login_again', async () => {
  const scripted = replies(PREVIEWED, refusedFor(403, 'session'));
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(replyPath(DECISION_ID), OWNER_PLACE);
  const screen = mount(ReplyScreen, { props: { id: DECISION_ID }, global });
  await vi.waitFor(() => expect(screen.text()).toContain('This decision waits for your approval'));
  await buttonNamed(screen, 'Confirm').trigger('click');
  await vi.waitFor(() => expect(screen.text()).toContain(STATEMENT));
  scripted['GET /api/owner/session'] = LOCKED;

  await buttonNamed(screen, 'Write it').trigger('click');

  await vi.waitFor(() => expect(sentTo(sent, 'GET /api/owner/session')).toHaveLength(2));
});

test.each<[string, ScriptedReply, string, string]>([
  ['refused for its confirm', refusedFor(403, 'confirm'), 'does not match the preview', 'Not written'],
  ['refused as spent', refusedFor(409, 'confirm spent'), 'already used', 'Not written'],
  ['refused by the hand-off', refusedFor(409, 'cli', HAND_OFF), HAND_OFF, 'Not written'],
  ['written', WRITTEN, 'Helm will post', 'Written'],
  ['stopped part-way', ok(cliResult({ status: 'stopped', reason: 'the second commit failed' })), 'Part of this was written', 'Stopped part-way'],
  ['given no answer', NO_ANSWER, 'nothing is known', 'Outcome unknown'],
  ['answered with a crash and no reason', CRASHED, 'nothing is known', 'Outcome unknown'],
])('replyScreen__when_the_write_is_%s__then_the_screen_says_what_happened', async (_case, answer, says, landsOn) => {
  const sent = scriptApi(replies(PREVIEWED, answer));
  const { router, global } = await screenSetup(replyPath(DECISION_ID), OWNER_PLACE);
  const screen = mount(ReplyScreen, { props: { id: DECISION_ID }, global });
  await vi.waitFor(() => expect(screen.text()).toContain('This decision waits for your approval'));
  await buttonNamed(screen, 'Confirm').trigger('click');
  await vi.waitFor(() => expect(screen.text()).toContain(STATEMENT));
  const confirmStep = screen.text();
  const writeIt = buttonNamed(screen, 'Write it');

  await Promise.all([writeIt.trigger('click'), writeIt.trigger('click')]);  // a double click: both land before any answer

  await vi.waitFor(() => expect(screen.text()).toContain(says));
  const buttonsLeft = screen.findAll('button').map((button) => button.text());
  const claimsNothingWritten = screen.text().includes('Nothing was written');
  const claimsPartWritten = screen.text().includes('Part of this was written');
  const onlyAnAnsweredRefusalCanSayIt = landsOn === 'Not written';  // with no answer, or a crash, a write may have landed
  expect([confirmStep.includes(`${DECISION_ID} · ok`) && confirmStep.includes(SHOWN_TAG), sentTo(sent, WRITES), heldInTheBrowser(CONFIRM, router),
    screen.get('h1').text(), buttonsLeft, claimsNothingWritten, claimsPartWritten])
    .toEqual([true, [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'ok', rec_tag: SHOWN_TAG, csrf: CSRF, confirm: CONFIRM }], false, landsOn,
      onlyAnAnsweredRefusalCanSayIt ? ['Preview again'] : [], onlyAnAnsweredRefusalCanSayIt, landsOn === 'Stopped part-way']);
});
