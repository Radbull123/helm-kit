import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { createMemoryHistory } from 'vue-router';
import { afterEach, expect, test, vi } from 'vitest';
import { api, BUILT_SCHEMA } from '../api/client';
import { ownerSessionView, type OwnerSession, type OwnerSessionEnvelope } from '../api/owner';
import type { RecordEnvelope } from '../api/views';
import { NO_RECOMMENDATION_LINE, STOPPED_LINE } from '../ownerSentences';
import { createAppRouter } from '../router';
import RecordScreen from '../screens/RecordScreen.vue';
import OwnerActionForm from './OwnerActionForm.vue';
import RecordPanel from './RecordPanel.vue';
import type { WaitingItem } from './waitingTypes';

const META = { memory_name: 'helm-memory', modules: [], loaded_at: '2026-11-18T09:00:00Z', failure_note: '', waiting_total: 1, pr_url_base: null };
const UNLOCK_URL = 'http://helm-cp.localhost:18800/owner/unlock';
const DECISION: WaitingItem = {
  type: 'decision', id: 'D-CTO-0007', kind: 'decision', bound_id: 'D-CTO-0007', bound_kind: 'decision', rec_tag: 'rec:dd0a9124',
  bound_section: 'Decision', module: 'billing', status: 'pending-review', priority: null, created: '2026-11-05',
  title: 'Archive paid invoices after a year', sections: [{ name: 'Decision', tokens: [{ text: 'Archive after a year.' }] }], digest_day: '2026-11-05',
  held_decision: '', held_statement: '',
};

const UNLOCKED = { state: 'unlocked' as const, csrf: 'token', ends_at: '2026-11-19 09:00 UTC' };
const CHANGED_TAG = 'rec:51ab66d6';
// The CLI's refusal of a text that changed after it was shown (bin/harness.py TagChanged), as the server's 409 carries it.
const CHANGED_REFUSAL = `refused: D-CTO-0007 changed after the page showed it: you saw rec:dd0a9124; it is now ${CHANGED_TAG}. Reload and read it again`;

function sessionEnvelope(session: Pick<OwnerSession, 'state'> & Partial<OwnerSession>): OwnerSessionEnvelope {
  return { schema: BUILT_SCHEMA, meta: META, view: { csrf: '', ends_at: '', unlock_url: '', env_file: '', ...session } };
}

async function mountForm(session: Pick<OwnerSession, 'state'> & Partial<OwnerSession>, item: WaitingItem = DECISION) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, sessionEnvelope(session));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  return mount(OwnerActionForm, { props: { item, prUrlBase: null }, global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
}

// A decision's record as the API serves it, carrying its waiting item; `recTag` is the version of its bound text.
function decisionRecord(id: string, recTag: string, sections: WaitingItem['sections'] = []): RecordEnvelope {
  return { schema: BUILT_SCHEMA, meta: META, view: { id, kind: 'decision', kind_label: 'Decision', module: 'billing', status: 'pending-review',
    title: [{ text: id }], facts: [], sections, answer: null, related: [], prs: [], created: '2026-11-05',
    reply: { ...DECISION, id, bound_id: id, rec_tag: recTag } } };
}

// openapi-fetch's POST is generic over its path; each stand-in answers one path, so its reply is cast once, here.
function answerPosts(...replies: readonly { readonly status: number; readonly data?: unknown; readonly error?: unknown }[]): void {
  const post = vi.spyOn(api, 'POST');
  for (const reply of replies) {
    post.mockResolvedValueOnce({ data: reply.data, error: reply.error, response: new Response(null, { status: reply.status }) } as never);
  }
}

function buttonsOf(block: VueWrapper): string[] {
  return block.findAll('button').map((button) => button.text());
}

async function press(block: VueWrapper, text: string): Promise<void> {
  await block.findAll('button').find((button) => button.text() === text)?.trigger('click');
  await flushPromises();
}

const PREVIEWED = { schema: BUILT_SCHEMA, meta: META, view: { confirm: 'token', waiting_type: 'decision', result: { status: 'preview',
  rec_tag: 'rec:dd0a9124', current_rec_tag: '', reason: '', echo: '', records: [], commits: [], released: [], answered: [],
  preview: { statement: 'ok', answer: '', files: [], source: '' } } } };

afterEach(() => {
  vi.restoreAllMocks();
});

test.each([
  ['off', { state: 'off' as const, env_file: '~/project/.env' }, [], ''],
  ['locked', { state: 'locked' as const, unlock_url: UNLOCK_URL }, [], 'Locked. Unlock to answer here.'],
  ['unlocked', UNLOCKED, ['Confirm', 'Reject with these words', 'Ask to clarify'], ''],
])('ownerActionForm__when_the_session_is_%s__then_it_offers_an_action_only_to_the_unlocked_owner', async (_state, session, buttons, note) => {
  const block = await mountForm(session);
  expect(buttonsOf(block)).toEqual(buttons);
  expect(block.findAll('a').map((link) => link.attributes('href'))).toEqual(session.state === 'locked' ? [UNLOCK_URL] : []);
  if (note) expect(block.text()).toContain(note);
  if (session.state === 'off') expect(block.text()).toBe('');  // nothing at all: no frame, no note
});

test('ownerActionForm__when_a_write_stops_part_way__then_it_says_to_preview_it_again', async () => {
  const stopped = { ...PREVIEWED.view.result, status: 'stopped', reason: 'the commit failed', preview: null };
  answerPosts({ status: 200, data: PREVIEWED }, { status: 200, data: { schema: BUILT_SCHEMA, meta: META, view: stopped } });
  const block = await mountForm(UNLOCKED);

  await press(block, 'Confirm');  // the approve of a decision
  await press(block, 'Write it');

  expect(block.text()).toContain(STOPPED_LINE);
});

test('ownerActionForm__when_the_team_gave_no_recommendation__then_it_says_there_is_nothing_to_approve', async () => {
  const block = await mountForm(UNLOCKED, { ...DECISION, sections: [{ name: 'Decision', tokens: [{ text: 'None.' }] }] });
  expect(block.text()).toContain(NO_RECOMMENDATION_LINE);
});

test('recordPanel__when_its_item_changes__then_the_answer_block_starts_again_at_the_offer', async () => {
  answerPosts({ status: 200, data: PREVIEWED });
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, sessionEnvelope(UNLOCKED));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const panel = mount(RecordPanel, { props: { view: decisionRecord('D-CTO-0007', 'rec:dd0a9124').view, prUrlBase: null },
                                     global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await press(panel, 'Confirm');

  await panel.setProps({ view: decisionRecord('D-CTO-0008', 'rec:dd0a9124').view });

  expect(buttonsOf(panel)).toEqual(['Confirm', 'Reject with these words', 'Ask to clarify']);
});

test('ownerActionForm__when_the_owner_leaves_a_refusal__then_the_item_is_read_again', async () => {
  let shownTag = 'rec:dd0a9124';
  // The reads the screen makes, answered by path; the record's tag is whatever the memory holds when it is read.
  vi.spyOn(api, 'GET').mockImplementation(((path: string) => Promise.resolve({
    data: path === '/api/owner/session' ? sessionEnvelope(UNLOCKED) : decisionRecord('D-CTO-0007', shownTag),
    response: new Response(null, { status: 200 }),
  })) as never);
  answerPosts({ status: 409, error: { schema: BUILT_SCHEMA, error: CHANGED_REFUSAL } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const screen = mount(RecordScreen, { props: { collection: 'decisions', id: 'D-CTO-0007' },
    global: { plugins: [router, [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }]] } });
  await flushPromises();
  await press(screen, 'Confirm');
  shownTag = CHANGED_TAG;  // the text changed in memory; the refusal above said so

  await press(screen, 'Back');

  expect(screen.text()).toContain(`version ${CHANGED_TAG}`);
});

test('ownerActionForm__when_the_owner_goes_back_to_the_record_after_a_stopped_write__then_the_offer_shows_again', async () => {
  vi.spyOn(api, 'GET').mockImplementation(((path: string) => Promise.resolve({
    data: path === '/api/owner/session' ? sessionEnvelope(UNLOCKED) : decisionRecord('D-CTO-0007', 'rec:dd0a9124'),
    response: new Response(null, { status: 200 }),
  })) as never);
  const stopped = { ...PREVIEWED.view.result, status: 'stopped', reason: 'the commit failed', preview: null };
  answerPosts({ status: 200, data: PREVIEWED }, { status: 200, data: { schema: BUILT_SCHEMA, meta: META, view: stopped } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const screen = mount(RecordScreen, { props: { collection: 'decisions', id: 'D-CTO-0007' },
    global: { plugins: [router, [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }]] } });
  await flushPromises();
  await press(screen, 'Confirm');
  await press(screen, 'Write it');

  await press(screen, 'Back to D-CTO-0007');

  expect(buttonsOf(screen)).toEqual(['Confirm', 'Reject with these words', 'Ask to clarify']);
});

test('recordPanel__when_the_owner_moves_from_the_offer_to_the_confirmation__then_the_record_shows_its_bound_section_again', async () => {
  answerPosts({ status: 200, data: PREVIEWED });
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, sessionEnvelope(UNLOCKED));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const withSection = { ...decisionRecord('D-CTO-0007', 'rec:dd0a9124').view, sections: DECISION.sections };
  const panel = mount(RecordPanel, { props: { view: withSection, prUrlBase: null }, global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  const headings = (): string[] => panel.findAll('h3').map((heading) => heading.text()).filter((text) => text === 'Decision');
  await flushPromises();
  expect(headings()).toEqual([]);  // the approve box shows the section while the offer stands

  await press(panel, 'Confirm');

  expect(headings()).toEqual(['Decision']);
});

const BOUND_TEXT = 'Archive after a year.';
const timesShown = (block: VueWrapper): number => block.text().split(BOUND_TEXT).length - 1;

test('recordScreen__when_a_preview_is_refused_because_the_text_changed_and_the_owner_goes_back__then_the_bound_text_shows_once', async () => {
  let shownTag = 'rec:dd0a9124';
  vi.spyOn(api, 'GET').mockImplementation(((path: string) => Promise.resolve({
    data: path === '/api/owner/session' ? sessionEnvelope(UNLOCKED) : decisionRecord('D-CTO-0007', shownTag, DECISION.sections),
    response: new Response(null, { status: 200 }),
  })) as never);
  answerPosts({ status: 409, error: { schema: BUILT_SCHEMA, error: CHANGED_REFUSAL } });
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const screen = mount(RecordScreen, { props: { collection: 'decisions', id: 'D-CTO-0007' },
    global: { plugins: [router, [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }]] } });
  await flushPromises();
  await press(screen, 'Confirm');
  shownTag = CHANGED_TAG;

  await press(screen, 'Back');

  expect(timesShown(screen)).toBe(1);  // the approve box shows it; the record's own section stays hidden
});

test('recordPanel__when_the_panel_is_reused_for_another_record__then_the_bound_text_shows_once', async () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { enabled: false } } });
  queryClient.setQueryData(ownerSessionView.key, sessionEnvelope(UNLOCKED));
  const router = createAppRouter(createMemoryHistory());
  await router.push('/decisions/D-CTO-0007');
  const panel = mount(RecordPanel, { props: { view: decisionRecord('D-CTO-0007', 'rec:dd0a9124', DECISION.sections).view, prUrlBase: null },
                                     global: { plugins: [router, [VueQueryPlugin, { queryClient }]] } });
  await flushPromises();

  await panel.setProps({ view: decisionRecord('D-CTO-0008', 'rec:dd0a9124', DECISION.sections).view });
  await flushPromises();

  expect(timesShown(panel)).toBe(1);
});
