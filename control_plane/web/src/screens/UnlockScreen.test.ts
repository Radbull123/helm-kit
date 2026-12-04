import { mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { LOCKED, NO_ANSWER, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_ON, type ScriptedReply } from '../owner/screenRuns';
import { UNLOCK_PATH } from '../paths';
import UnlockScreen from './UnlockScreen.vue';

const TYPED = '7r2k 9dpa m4qx h1tb';  // a code as a person may type it; the server reads it the same

afterEach(() => {
  vi.restoreAllMocks();
});

test.each<[string, ScriptedReply, string]>([
  ['made with another key', refusedFor(403, 'forged'), 'used or has expired'],
  ['no code at all', refusedFor(400, 'malformed'), 'four groups'],
  ['older than five minutes', refusedFor(403, 'expired'), 'used or has expired'],
  ['used before', refusedFor(403, 'used'), 'used or has expired'],
  ['typed while a login is active', refusedFor(409, 'login active'), 'Lock it first'],
  ['given no answer', NO_ANSWER, 'whether you are unlocked'],
  ['granted', UNLOCKED, 'logged in as the owner until'],
])('unlockScreen__when_the_code_is_%s__then_the_screen_says_so', async (_case, answer, says) => {
  const sent = scriptApi({ 'GET /api/access': WRITES_ON, 'GET /api/owner/session': LOCKED, 'POST /api/owner/unlock': answer });
  const { global } = await screenSetup(UNLOCK_PATH, OWNER_PLACE);
  const screen = mount(UnlockScreen, { global });
  await vi.waitFor(() => expect(screen.find('input[name="code"]').exists()).toBe(true));
  const field = screen.get('input[name="code"]');
  const autocomplete = field.attributes('autocomplete');

  await field.setValue(TYPED);
  await screen.get('form').trigger('submit');

  await vi.waitFor(() => expect(screen.text()).toContain(says));
  expect([autocomplete, sentTo(sent, 'POST /api/owner/unlock')]).toEqual(['off', [{ code: TYPED }]]);
});
