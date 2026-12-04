import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import App from '../App.vue';
import { readTime } from '../frame';
import type { PagePlace } from '../owner/ownerOrigin';
import {
  buttonNamed, CSRF, ENDS_AT, LOCKED, LOOPBACK_PLACE, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_OFF, WRITES_ON,
  type ScriptedReply,
} from '../owner/screenRuns';
import { UNLOCK_PATH } from '../paths';
import OwnerAccess from './OwnerAccess.vue';

const START_PATH = '/';
const ACCESS_READ = 'GET /api/access';
const SESSION_READ = 'GET /api/owner/session';
const LOCK_CALL = 'POST /api/owner/lock';
const MEMORY = ok({ name: 'helm-memory', modules: ['billing'], loaded_at: '2026-12-03T09:00:00Z', reload_failure: null });

afterEach(() => {
  vi.restoreAllMocks();
});

// A live login is scripted in the first two cases too: a line that asked for it would show it.
test.each<[string, PagePlace, ScriptedReply, ScriptedReply, string, readonly string[], boolean, boolean]>([
  ['writes are off', OWNER_PLACE, WRITES_OFF, UNLOCKED, '~/project/.env', [], false, false],
  ['the page is off the owner host', LOOPBACK_PLACE, WRITES_ON, UNLOCKED, 'To act as the owner', ['http://helm-cp.localhost:18800/unlock'], false, false],
  ['no login is active', OWNER_PLACE, WRITES_ON, LOCKED, 'harness web unlock', [UNLOCK_PATH], false, true],
  ['the owner is unlocked', OWNER_PLACE, WRITES_ON, UNLOCKED, `Unlocked as the owner until ${readTime(ENDS_AT)}`, [], true, true],
])('ownerAccess__when_%s__then_the_line_says_what_the_owner_can_do', async (_case, place, access, session, says, links, lockable, asked) => {
  const sent = scriptApi({ [ACCESS_READ]: access, [SESSION_READ]: session });
  const { global } = await screenSetup(START_PATH, place);
  const line = mount(OwnerAccess, { global });

  await vi.waitFor(() => expect(line.text()).toContain(says));

  const shown = line.findAll('a').map((link) => link.attributes('href'));
  expect([shown, line.findAll('button').length > 0, sentTo(sent, SESSION_READ).length > 0]).toEqual([links, lockable, asked]);
});

test('ownerAccess__when_lock_is_answered__then_the_unlock_screen_says_the_login_ended', async () => {
  const sent = scriptApi({ 'GET /api/memory': MEMORY, [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [LOCK_CALL]: LOCKED });
  const { router, global } = await screenSetup(UNLOCK_PATH, OWNER_PLACE);
  const app = mount(App, { global });
  await vi.waitFor(() => expect(app.text()).toContain('Unlocked as the owner until'));

  await buttonNamed(app, 'Lock').trigger('click');

  await vi.waitFor(() => expect(app.text()).toContain('The owner login has ended.'));
  expect([sentTo(sent, LOCK_CALL), router.currentRoute.value.fullPath]).toEqual([[{ csrf: CSRF }], '/unlock?ended']);
});

test('ownerAccess__when_lock_is_refused__then_the_line_says_why', async () => {
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [LOCK_CALL]: refusedFor(403, 'csrf') });
  const { router, global } = await screenSetup(START_PATH, OWNER_PLACE);
  const line = mount(OwnerAccess, { global });
  await vi.waitFor(() => expect(line.text()).toContain('Unlocked as the owner until'));

  await buttonNamed(line, 'Lock').trigger('click');

  await vi.waitFor(() => expect(line.find('[role="alert"]').exists()).toBe(true));
  await flushPromises();
  expect([line.get('[role="alert"]').text(), router.currentRoute.value.fullPath]).toEqual([expect.stringContaining('owner token is out of date'), START_PATH]);
});
