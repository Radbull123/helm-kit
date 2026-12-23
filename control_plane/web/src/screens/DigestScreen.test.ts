// The digest page as the owner meets it: the day the address picks, which days wait for him, the head of the day shown, and what a
// day that cannot be shown leaves on screen.
import { enableAutoUnmount, mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import example from '../../../../kit/tests/fixtures/digest_day_view.json?raw';
import { problemSentence } from '../api/problems';
import type { DigestDayView, DigestsReply } from '../api/resources';
import { heldReply, NOT_FOUND, ok, OWNER_PLACE, paramsSentTo, screenSetup, scriptApi, type ScriptedReply } from '../owner/screenRuns';
import DigestScreen from './DigestScreen.vue';

enableAutoUnmount(afterEach);

const DAY: DigestDayView = JSON.parse(example);
const DAY_READ = 'GET /api/digests/{day}';
const OLDER_DAY = '2026-11-05';
const DAYS: DigestsReply = { items: [{ day: DAY.day, label: 'Fri 6 Nov', waits: 1 }, { day: OLDER_DAY, label: 'Thu 5 Nov', waits: 0 }] };
const SUMMARY = 'Invoices now go out by email.';
const COUNTS = { waits: 3, decisions: 5, open_escalations: 2, merges: 4 };  // four different numbers, so a swapped tile shows
const NOT_FOUND_SENTENCE = problemSentence({ kind: 'not-found' });

afterEach(() => {
  vi.restoreAllMocks();
});

// Waits for what the day's read puts on screen: the day's head, or the sentence of its refusal.
async function mountDigest(address: string, dayReply: ScriptedReply = ok(DAY), awaited: string = DAY.title, listReply = ok(DAYS)) {
  const replies: Record<string, ScriptedReply> = { 'GET /api/digests': listReply, [DAY_READ]: dayReply };
  const sent = scriptApi(replies);
  const { global } = await screenSetup(address, OWNER_PLACE);
  const wrapper = mount(DigestScreen, { global });
  await vi.waitFor(() => expect(wrapper.text()).toContain(awaited));
  return { wrapper, sent, replies };
}

test.each<[string, string, string]>([
  ['no day', '/digest', DAY.day],
  ['an older day', `/digest/${OLDER_DAY}`, OLDER_DAY],
])('digestScreen__when_the_address_names_%s__then_that_day_is_read_and_is_the_current_one', async (_case, address, day) => {
  const { wrapper, sent } = await mountDigest(address);

  const current = wrapper.findAll('[aria-current="page"]').map((link) => link.attributes('href'));
  const chosen = wrapper.get('select').element.value;

  expect({ read: paramsSentTo(sent, DAY_READ), current, chosen }).toEqual({ read: [{ path: { day } }], current: [`/digest/${day}`], chosen: day });
});

test('digestScreen__when_one_day_waits_and_one_is_settled__then_each_says_so_in_its_own_colour', async () => {
  const { wrapper } = await mountDigest('/digest');

  const notes = wrapper.findAll('nav a > span:last-child')
    .map((note) => [note.text(), note.classes().includes('text-s-amber'), note.classes().includes('text-muted')]);

  expect(notes).toEqual([['1 waits for you', true, false], ['all settled', false, true]]);
});

test.each<[string, string | null, readonly string[]]>([
  ['a Summary', SUMMARY, ['Summary', SUMMARY]],
  ['no Summary', null, []],
])('digestScreen__when_the_view_has_%s__then_the_head_shows_the_view_s_own_words_and_counts', async (_case, summary, shown) => {
  const { wrapper } = await mountDigest('/digest', ok({ ...DAY, counts: COUNTS, summary }));

  const tiles = wrapper.findAll('dl > div').map((tile) => [tile.get('dd').text(), tile.get('dt').text()]);

  expect(wrapper.get('h1').text()).toBe(DAY.title);
  expect(wrapper.text()).toContain(`digest/${DAY.day}.md · Daily digest`);
  expect(tiles).toEqual([['3', 'waits for your verdict'], ['5', 'decisions'], ['2', 'open escalations'], ['4', 'PRs merged']]);
  expect(['Summary', SUMMARY].filter((words) => wrapper.text().includes(words))).toEqual(shown);
});

test('digestScreen__when_the_address_names_a_day_with_no_digest__then_it_says_so_beside_a_picker_with_no_current_day', async () => {
  const { wrapper } = await mountDigest('/digest/2026-11-01', NOT_FOUND, NOT_FOUND_SENTENCE);

  await vi.waitFor(() => expect(wrapper.findAll('nav a').map((link) => link.attributes('href')))
    .toEqual([`/digest/${DAY.day}`, `/digest/${OLDER_DAY}`]));
  expect(wrapper.findAll('[aria-current="page"]')).toHaveLength(0);
  expect([...wrapper.get('select').element.selectedOptions].map((option) => option.text)).toEqual(['Pick a day']);
});

test('digestScreen__when_a_day_that_is_not_found_follows_one_that_showed__then_the_earlier_head_is_gone', async () => {
  const { wrapper, replies } = await mountDigest('/digest');
  const held = heldReply(NOT_FOUND);
  replies[DAY_READ] = held.reply;

  await wrapper.get(`a[href="/digest/${OLDER_DAY}"]`).trigger('click');
  await vi.waitFor(() => expect(wrapper.find('h1').exists()).toBe(false));  // the read is still unanswered

  held.release();
  await vi.waitFor(() => expect(wrapper.text()).toContain(NOT_FOUND_SENTENCE));
  expect(wrapper.find('h1').exists()).toBe(false);
});

test('digestScreen__when_the_list_cannot_be_read__then_its_sentence_stands_beside_the_day_the_address_names', async () => {
  const detail = 'harness cannot read the digests; run harness doctor to see why';
  const refused = { status: 503, body: { type: 'about:blank', title: 'Service Unavailable', status: 503, detail } };

  const { wrapper } = await mountDigest(`/digest/${DAY.day}`, ok(DAY), detail, refused);

  await vi.waitFor(() => expect(wrapper.get('h1').text()).toBe(DAY.title));
});

test('digestScreen__when_there_is_no_digest__then_it_says_how_one_is_written', async () => {
  const said = 'No digest yet. Helm writes one with harness digest build.';

  const { wrapper } = await mountDigest('/digest', ok(DAY), said, ok({ items: [] }));

  expect(wrapper.text()).toContain(said);
});
