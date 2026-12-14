import { mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { CliResult, PreviewReply, ReplyTargetReply } from '../api/owner';
import OwnerReply from './OwnerReply.vue';
import {
  buttonNamed, CSRF, heldInTheBrowser, LOCKED, NO_ANSWER, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON, type ScriptedReply,
} from './screenRuns';

const DECISION_ID = 'D-T-9102';
const RECORD_PATH = `/decisions/${DECISION_ID}`;
const SHOWN_TAG = 'rec:dd0a9124';
const WORDS = 'Archive them after two years.';
const CYRILLIC_WORDS = 'а'.repeat(1400);  // well inside 2000 characters, and 8,400 bytes once urlencoded (%D0%B0 each)
const CHANGED = 'D-T-9102 changed after the page showed it';
const HAND_OFF = 'harness web is not taking owner writes now, so nothing was sent; start harness web and try again';
const CRASHED = { status: 500, body: { type: 'about:blank', title: 'x', status: 500 } };  // answered, but with no reason: no gate refused it
const STATEMENT = 'Archive paid invoices after a year.';
const CONFIRM = `1796374800.${'a'.repeat(64)}.${'b'.repeat(64)}`;
const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const TARGET_READ = 'GET /api/owner/targets/{record_id}';
const PREVIEWS = 'POST /api/owner/previews';
const WRITES = 'POST /api/owner/writes';
const TARGET = ok({
  type: 'decision', id: DECISION_ID, bound_id: DECISION_ID, bound_kind: 'decision', bound_section: 'Decision',
  bound_text: 'Archive after a year.', rec_tag: SHOWN_TAG, digest_day: '2026-11-05', recommends: true, verdict: true,
} satisfies ReplyTargetReply);
const FORM_PROPS = { id: DECISION_ID };

function cliResult(fields: Partial<CliResult>): CliResult {
  return { status: 'written', records: [], commits: [], released: [], answered: [], echo: '', reason: '', rec_tag: SHOWN_TAG,
    current_rec_tag: '', preview: null, ...fields };
}

const PREVIEWED = ok({ result: cliResult({ status: 'preview', preview: { statement: STATEMENT, answer: '', files: [`decisions/${DECISION_ID}.md`],
  source: `the owner via control plane; ${SHOWN_TAG}` } }), confirm: CONFIRM } satisfies PreviewReply);
const WRITTEN = ok(cliResult({ commits: ['c0ffee1'], records: [{ step: 'verdict', id: DECISION_ID, commit: 'c0ffee1' }],
  echo: `Recorded via control plane: ${DECISION_ID} = 'ok'` }));

function replies(previewAnswer: ScriptedReply, writeAnswer: ScriptedReply): Record<string, ScriptedReply> {
  return { [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [TARGET_READ]: TARGET, [PREVIEWS]: previewAnswer, [WRITES]: writeAnswer };
}

// The login ends as this route's refusal is answered, so the one session read after it is the one the refusal asked for.
function endLoginOn(scripted: Record<string, ScriptedReply>, route: string): void {
  Object.defineProperty(scripted, route, {
    get: () => {
      scripted[SESSION_READ] = LOCKED;
      return refusedFor(403, 'session');
    },
  });
}

async function confirmThrough(page: VueWrapper, approve: string): Promise<void> {
  await vi.waitFor(() => buttonNamed(page, approve));
  await buttonNamed(page, approve).trigger('click');
  await vi.waitFor(() => buttonNamed(page, 'Write it'));
}

afterEach(() => {
  vi.restoreAllMocks();
});

test.each<[string, string, ScriptedReply, string]>([
  ['a stale csrf token', WORDS, refusedFor(403, 'csrf'), 'Reload the page'],
  ['an ended login', WORDS, refusedFor(403, 'session'), 'Unlock again'],
  ['a refusal of harness owner', WORDS, refusedFor(409, 'cli', CHANGED), `${CHANGED} Nothing was written.`],
  ['words past the size an owner body may have', CYRILLIC_WORDS, refusedFor(413, 'too large'), 'Shorten your words'],
])('ownerReply__when_the_preview_is_refused_for_%s__then_the_compose_step_says_why', async (_case, typed, answer, says) => {
  const sent = scriptApi(replies(answer, WRITTEN));
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await vi.waitFor(() => expect(form.find('textarea').exists()).toBe(true));

  await form.get('textarea').setValue(typed);
  await buttonNamed(form, 'Reject with these words').trigger('click');

  await vi.waitFor(() => expect(form.find('[role="alert"]').exists()).toBe(true));
  expect([form.get('[role="alert"]').text(), form.get('textarea').element.value, sentTo(sent, PREVIEWS)]).toEqual([
    expect.stringContaining(says), typed,
    [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'no', rec_tag: SHOWN_TAG, words: typed, csrf: CSRF }],
  ]);
});

test.each<[string, string, (form: VueWrapper) => Promise<void>]>([
  ['its preview', PREVIEWS, async (form) => {
    await (await vi.waitFor(() => buttonNamed(form, 'Confirm'))).trigger('click');
  }],
  ['its target read', TARGET_READ, async () => undefined],
])('ownerReply__when_%s_is_refused_because_the_login_ended__then_the_form_reads_the_login_again_and_says_it_is_locked', async (_case, refusedRoute, act) => {
  const scripted = replies(PREVIEWED, WRITTEN);
  endLoginOn(scripted, refusedRoute);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });

  await act(form);

  await vi.waitFor(() => expect(form.text()).toContain('Locked.'));
  expect(sentTo(sent, SESSION_READ)).toHaveLength(2);
});

test('ownerReply__when_the_write_is_refused_because_the_login_ended__then_the_form_reads_the_login_again', async () => {
  const scripted = replies(PREVIEWED, WRITTEN);
  endLoginOn(scripted, WRITES);
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await confirmThrough(form, 'Confirm');

  await buttonNamed(form, 'Write it').trigger('click');

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ)).toHaveLength(2));
});

test.each<[string, ScriptedReply, string, string]>([
  ['refused for its confirm', refusedFor(403, 'confirm'), 'does not match the preview', 'Not written'],
  ['refused as spent', refusedFor(409, 'confirm spent'), 'already used', 'Not written'],
  ['refused by the hand-off', refusedFor(409, 'cli', HAND_OFF), HAND_OFF, 'Not written'],
  ['written', WRITTEN, 'Helm will post', 'Written'],
  ['stopped part-way', ok(cliResult({ status: 'stopped', reason: 'the second commit failed' })), 'Part of this was written', 'Stopped part-way'],
  ['given no answer', NO_ANSWER, 'nothing is known', 'Outcome unknown'],
  ['answered with a crash and no reason', CRASHED, 'nothing is known', 'Outcome unknown'],
])('ownerReply__when_the_write_is_%s__then_the_form_says_what_happened', async (_case, answer, says, landsOn) => {
  const sent = scriptApi(replies(PREVIEWED, answer));
  const { router, global } = await screenSetup(RECORD_PATH, OWNER_PLACE);
  const form = mount(OwnerReply, { props: FORM_PROPS, global });
  await confirmThrough(form, 'Confirm');
  const confirmStep = form.text();
  const writeIt = buttonNamed(form, 'Write it');

  await Promise.all([writeIt.trigger('click'), writeIt.trigger('click')]);  // a double click: both land before any answer

  await vi.waitFor(() => expect(form.text()).toContain(says));
  const buttonsLeft = form.findAll('button').map((button) => button.text());
  const claimsNothingWritten = form.text().includes('Nothing was written');
  const claimsPartWritten = form.text().includes('Part of this was written');
  const onlyAnAnsweredRefusalCanSayIt = landsOn === 'Not written';  // with no answer, or a crash, a write may have landed
  expect([confirmStep.includes(`${DECISION_ID} · ok`) && confirmStep.includes(SHOWN_TAG), sentTo(sent, WRITES), heldInTheBrowser(CONFIRM, router),
    form.get('h2').text(), buttonsLeft, claimsNothingWritten, claimsPartWritten])
    .toEqual([true, [{ kind: 'verdict', decision_id: DECISION_ID, verdict: 'ok', rec_tag: SHOWN_TAG, csrf: CSRF, confirm: CONFIRM }], false, landsOn,
      onlyAnAnsweredRefusalCanSayIt ? ['Preview again'] : [], onlyAnAnsweredRefusalCanSayIt, landsOn === 'Stopped part-way']);
});
