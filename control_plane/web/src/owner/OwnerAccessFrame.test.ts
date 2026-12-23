import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import App from '../App.vue';
import { readTime } from '../frame';
import type { PagePlace } from './ownerOrigin';
import {
  buttonNamed, CSRF, ENDS_AT, LOCKED, LOOPBACK_PLACE, NO_ANSWER, ok, OWNER_PLACE, refusedFor, screenSetup, scriptApi, sentTo, UNLOCKED, WRITES_OFF, WRITES_ON,
  type ScriptedReply,
} from './screenRuns';
import { UNLOCK_PATH } from '../paths';
import OwnerAccessFrame from './OwnerAccessFrame.vue';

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
  const line = mount(OwnerAccessFrame, { global });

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
  const line = mount(OwnerAccessFrame, { global });
  await vi.waitFor(() => expect(line.text()).toContain('Unlocked as the owner until'));

  await buttonNamed(line, 'Lock').trigger('click');

  await vi.waitFor(() => expect(line.find('[role="alert"]').exists()).toBe(true));
  await flushPromises();
  expect([line.get('[role="alert"]').text(), router.currentRoute.value.fullPath]).toEqual([expect.stringContaining('You unlocked again after this page was opened'), START_PATH]);
});

test('ownerAccess__when_lock_gets_no_answer__then_the_line_says_to_reload_and_does_not_point_at_an_item', async () => {
  scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [LOCK_CALL]: NO_ANSWER });
  const { global } = await screenSetup(START_PATH, OWNER_PLACE);
  const line = mount(OwnerAccessFrame, { global });
  await vi.waitFor(() => expect(line.text()).toContain('Unlocked as the owner until'));

  await buttonNamed(line, 'Lock').trigger('click');

  await vi.waitFor(() => expect(line.find('[role="alert"]').exists()).toBe(true));
  const alert = line.get('[role="alert"]').text();
  expect([alert.includes('whether you are unlocked'), alert.includes('Waiting for you')]).toEqual([true, false]);
});

// An ended login, the other reason that reads the login again, is held by each part that posts: OwnerReply.test.ts and TaskStatus.test.ts.
test('ownerAccess__when_lock_is_refused_for_csrf__then_the_line_reads_the_login_again_and_stops_saying_unlocked', async () => {
  const scripted: Record<string, ScriptedReply> = { [ACCESS_READ]: WRITES_ON, [SESSION_READ]: UNLOCKED, [LOCK_CALL]: refusedFor(403, 'csrf') };
  const sent = scriptApi(scripted);
  const { global } = await screenSetup(START_PATH, OWNER_PLACE);
  const line = mount(OwnerAccessFrame, { global });
  await vi.waitFor(() => expect(line.text()).toContain('Unlocked as the owner until'));
  scripted[SESSION_READ] = LOCKED;

  await buttonNamed(line, 'Lock').trigger('click');

  await vi.waitFor(() => expect(line.text()).toContain('harness web unlock'));
  expect([line.text().includes('Unlocked as the owner'), sentTo(sent, SESSION_READ)]).toEqual([false, [undefined, undefined]]);
});

test('ownerAccess__when_the_login_is_not_read__then_the_line_shows_no_unlock_address', async () => {
  const sent = scriptApi({ [ACCESS_READ]: WRITES_ON, [SESSION_READ]: NO_ANSWER });
  const { global } = await screenSetup(START_PATH, OWNER_PLACE);
  const line = mount(OwnerAccessFrame, { global });

  await vi.waitFor(() => expect(sentTo(sent, SESSION_READ).length).toBeGreaterThan(0));
  await flushPromises();

  const text = line.text();
  expect([line.findAll('a').length, text.includes('harness web unlock'), text.includes(OWNER_PLACE.hostname)]).toEqual([0, false, false]);
});
