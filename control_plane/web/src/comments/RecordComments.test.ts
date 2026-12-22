// A record's history at the end of its page: the newest entries, the older ones a press away, and a failed read that says so.
import { enableAutoUnmount, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import type { ThreadEntry, ThreadPage } from '../api/resources';
import Page from '../components/Page.vue';
import { readTime } from '../frame';
import { buttonNamed, LOCKED, NO_ANSWER, ok, OWNER_PLACE, paramsSentTo, screenSetup, scriptApi, WRITES_ON, type ScriptedReply } from '../owner/screenRuns';
import { reply } from '../record/replyFixtures';
import RecordScreen from '../screens/RecordScreen.vue';

enableAutoUnmount(afterEach);

const RECORD_ID = 'EV-billing-9101';
const THREAD_READ = 'GET /api/records/{record_id}/thread';
const BLOCK = 'section[aria-label="Comments"]';
const UNREAD = 'The comments could not be read. Reload the page to try again.';
const NONE_YET = 'No comments yet.';
const SERVER_DOWN_WORDS = 'server is not answering';
const WRITTEN_AT = '2026-12-21T10:14:26Z';
const CRASHED: ScriptedReply = { status: 500, body: { type: 'about:blank', title: 'Internal Server Error', status: 500 } };

function notes(first: number, last: number): ThreadEntry[] {
  return Array.from({ length: last - first + 1 }, (_, index) => ({
    id: `e${first + index}`, at: WRITTEN_AT, author: { kind: 'owner' as const, label: 'Anna' }, entry_kind: 'comment',
    text: `Note ${first + index}`,
  }));
}

const textsOf = (first: number, last: number): string[] => notes(first, last).map((entry) => entry.text);
const shownTexts = (screen: VueWrapper): string[] => screen.findAll(`${BLOCK} article p`).map((text) => text.text());

const SESSION_ENTRY: ThreadEntry = { ...notes(4, 4)[0]!, author: { kind: 'session', label: 'claude-code · 0a1b2c3d' } };
const STATUS_ENTRY: ThreadEntry = { ...notes(5, 5)[0]!, entry_kind: 'status' };
const NEWEST = ok({ total: 23, entries: [SESSION_ENTRY, STATUS_ENTRY, ...notes(6, 23)], older: 'e4' } satisfies ThreadPage);
const OLDER = ok({ total: 23, entries: notes(1, 3), older: null } satisfies ThreadPage);
const EMPTY = ok({ total: 0, entries: [], older: null } satisfies ThreadPage);

function pageReplies(thread: ScriptedReply): Record<string, ScriptedReply> {
  return {
    'GET /api/access': WRITES_ON, 'GET /api/owner/session': LOCKED,
    'GET /api/evidence/{record_id}': ok(reply('evidence', {}, { id: RECORD_ID })), [THREAD_READ]: thread,
  };
}

async function opened(replies: Record<string, ScriptedReply>) {
  const sent = scriptApi(replies);
  const { global, queryClient } = await screenSetup(`/evidence/${RECORD_ID}`, OWNER_PLACE);
  const screen = mount(RecordScreen, { props: { collection: 'evidence', id: RECORD_ID }, global });
  return { sent, screen, queryClient };
}

afterEach(() => {
  vi.restoreAllMocks();
});

test('recordComments__when_older_is_pressed__then_the_entries_before_join_above_those_shown', async () => {
  const replies = pageReplies(NEWEST);
  const { sent, screen } = await opened(replies);
  await vi.waitFor(() => buttonNamed(screen, 'Older'));
  const block = screen.get(BLOCK);
  expect([block.get('h2').text(), shownTexts(screen)]).toEqual(['Comments23', textsOf(4, 23)]);
  replies[THREAD_READ] = OLDER;

  await buttonNamed(screen, 'Older').trigger('click');

  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(textsOf(1, 23)));
  const path = { record_id: RECORD_ID };
  expect([paramsSentTo(sent, THREAD_READ), block.findAll('button').length])
    .toEqual([[{ path, query: {} }, { path, query: { before: 'e4' } }], 0]);
});

test('recordComments__when_entries_are_shown__then_only_a_session_s_head_says_session', async () => {
  const { screen } = await opened(pageReplies(NEWEST));
  await vi.waitFor(() => buttonNamed(screen, 'Older'));

  const articles = screen.findAll(`${BLOCK} article`).slice(0, 2);  // the session's, then an owner's status entry

  const heads = articles.map((article) => article.findAll('span').map((part) => part.text()));
  const shownAt = readTime(WRITTEN_AT);  // the reader's own time zone; the format has its own tests
  expect(heads).toEqual([['claude-code · 0a1b2c3d', 'session', shownAt], ['Anna', 'status', shownAt]]);
  expect(articles[1]!.text()).not.toContain('session');
});

test('recordComments__when_a_record_page_is_drawn__then_the_block_is_its_last_element', async () => {
  const { screen } = await opened(pageReplies(NEWEST));

  await vi.waitFor(() => buttonNamed(screen, 'Older'));

  expect(screen.getComponent(Page).element.lastElementChild).toBe(screen.get(BLOCK).element);
});

test('recordComments__when_a_thread_read_fails__then_the_block_says_it_could_not_read_it', async () => {
  const replies = pageReplies(CRASHED);
  const { screen, queryClient } = await opened(replies);
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(UNREAD));
  expect(screen.get(BLOCK).text()).not.toContain(NONE_YET);
  replies[THREAD_READ] = EMPTY;  // the sentence a failed read must not say, seen where it is true
  await queryClient.invalidateQueries();
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(NONE_YET));
  replies[THREAD_READ] = NO_ANSWER;
  await queryClient.invalidateQueries();
  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(SERVER_DOWN_WORDS));
  expect(screen.get(BLOCK).text()).not.toContain(NONE_YET);
  replies[THREAD_READ] = NEWEST;
  await queryClient.invalidateQueries();
  await vi.waitFor(() => buttonNamed(screen, 'Older'));
  replies[THREAD_READ] = CRASHED;

  await buttonNamed(screen, 'Older').trigger('click');

  await vi.waitFor(() => expect(screen.get(BLOCK).text()).toContain(UNREAD));
  expect(shownTexts(screen)).toEqual(textsOf(4, 23));
  replies[THREAD_READ] = OLDER;
  await buttonNamed(screen, 'Older').trigger('click');
  await vi.waitFor(() => expect(shownTexts(screen)).toEqual(textsOf(1, 23)));
  expect(screen.get(BLOCK).text()).not.toContain(UNREAD);
});
