// The report under a digest day's head, mounted inside the day as the page draws it, from the view the CLI's tests share.
import { enableAutoUnmount, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test } from 'vitest';
import example from '../../../../kit/tests/fixtures/digest_day_view.json?raw';
import type { DigestDayView } from '../api/resources';
import { OWNER_PLACE, screenSetup } from '../owner/screenRuns';
import DigestDay from './DigestDay.vue';

enableAutoUnmount(afterEach);

const DAY: DigestDayView = { ...JSON.parse(example), waiting: [] };  // the verdict cards have tests of their own
const LONG_LINE = 'Keep the invoice layout as it is, whatever the customer. '.repeat(10).trim();
const PULL_URL = 'https://github.com/example/billing/pull/12';

async function mountDay(changed: Partial<DigestDayView>): Promise<VueWrapper> {
  const { global } = await screenSetup('/digest', OWNER_PLACE);
  return mount(DigestDay, { props: { view: { ...DAY, ...changed } }, global });
}

// Asked of the element itself: findAll on a component with several roots does not keep the page's order.
function textsOf(wrapper: { readonly element: Element }, selector: string): readonly string[] {
  return Array.from(wrapper.element.querySelectorAll(selector), (found) => found.textContent.trim());
}

test('digestReport__when_the_decisions_are_not_in_id_order__then_each_keeps_its_place_its_whole_line_and_its_link', async () => {
  const wrapper = await mountDay({ decisions: [{ id: 'D-T-9002', line: LONG_LINE }, { id: 'D-T-9004', line: 'Send invoices by email.' },
    { id: 'D-CTO-9001', line: 'Number invoices per year.' }] });

  const list = wrapper.get('ul');

  expect(textsOf(list, 'li')).toEqual([`${LONG_LINE} D-T-9002`, 'Send invoices by email. D-T-9004', 'Number invoices per year. D-CTO-9001']);
  expect(list.findAll('a').map((link) => link.attributes('href'))).toEqual(['/decisions/D-T-9002', '/decisions/D-T-9004', '/decisions/D-CTO-9001']);
  expect(textsOf(wrapper, 'h2')).toContain('What you decided3');
});

test.each<[string, string, string]>([
  ['the day alone', DAY.day, 'Tasks moved'],
  ['earlier days too', '2026-11-03', 'Tasks moved since Tue 3 Nov'],
])('digestReport__when_the_digest_covers_%s__then_the_heading_of_the_moved_tasks_says_so', async (_case, since, heading) => {
  expect(textsOf(await mountDay({ since }), 'h2')).toContain(heading);
});

test('digestReport__when_a_lane_holds_tasks__then_each_shows_its_name_move_merged_prs_and_next_step', async () => {
  const goesOn = { id: 'BIL-904', title: 'Remind late payers', from_status: 'pending', to_status: 'in_progress', merges: [], next: null };
  const added = DAY.moves.new_and_retired.flatMap((move) => [move, { ...move, id: 'BIL-904' }]);
  const wrapper = await mountDay({ moves: { done: [...DAY.moves.done, goesOn], started: [goesOn], new_and_retired: added } });

  const lanes = wrapper.findAll('section').map((lane) => [lane.get('h3').text(),
    ...lane.findAll('li').map((row) => [...row.element.children].map((part) => part.textContent))]);

  expect(lanes).toEqual([
    ['Done today', ['Send invoices by email', 'BIL-901 · in progress → done#12', 'Next: BIL-902 can start'],
      ['Remind late payers', 'BIL-904 · stays in progress']],
    ['Started today', ['Remind late payers', 'BIL-904 · pending → in progress']],
    ['New and retired', ['BIL-903..BIL-904 new → pending · 2 tasks']],
  ]);
  const pullLink = wrapper.get(`a[href="${PULL_URL}"]`);
  expect([pullLink.text(), pullLink.attributes('target')]).toEqual(['#12', '_blank']);
});

test('digestReport__when_leads_have_a_next_step_or_none__then_each_has_its_own_row', async () => {
  const wrapper = await mountDay({ next: [...DAY.next, { lead: 'Shipping', feature: null, title: null }, { lead: 'Support', feature: 'SUP-901', title: null }] });

  expect(textsOf(wrapper, 'dl > dt')).toEqual(['Billing', 'Shipping', 'Support']);
  expect(textsOf(wrapper, 'dl > dd')).toEqual(['Remind late payers · BIL-902', 'no next step recorded', 'SUP-901']);
});

// Every channel name harness writes, the clean ones first as the view orders them.
const CLEAN_CHANNELS = ['helm-chat', 'relayed', 'control-pane'];
const EVERY_CHANNEL = [...CLEAN_CHANNELS, 'other (flagged)', 'control-pane (flagged: no Channel trailer)'];
const CLEAN_WORDS = '1 Helm chat, 1 relayed from another chat, 1 Control Plane';

test.each<[string, readonly string[], readonly string[], string, readonly string[]]>([
  ['nothing', CLEAN_CHANNELS, [], `${CLEAN_WORDS}. Nothing is flagged.`, []],
  ['a record of each kind and a commit', [...EVERY_CHANNEL, 'carrier-pigeon'], ['D-T-9002', 'Q-billing-9001', 'E-9001', 'BIL-901', 'd4e5f6a7b'],
    `${CLEAN_WORDS}, 1 from elsewhere (flagged), 1 unconfirmed Control Plane (flagged), 1 carrier-pigeon. Flagged: D-T-9002, Q-billing-9001, E-9001, BIL-901, d4e5f6a7b.`,
    ['/decisions/D-T-9002', '/questions/Q-billing-9001', '/escalations/E-9001', '/tasks/BIL-901']],
])('digestReport__when_the_write_check_flags_%s__then_it_counts_each_channel_in_words_and_links_each_record', async (_case, names, flagged, ending, links) => {
  const channels = names.map((channel) => ({ channel, count: 1 }));
  const wrapper = await mountDay({ write_check: { channels, flagged: [...flagged] } });

  expect(textsOf(wrapper, 'p')).toContain(`Your writes in this digest: ${ending}`);
  expect(wrapper.findAll('p a').map((link) => link.attributes('href'))).toEqual(links);
});

test('digestReport__when_a_day_is_shown__then_its_details_are_closed_and_hold_the_rows_as_given', async () => {
  const wrapper = await mountDay({ details: [{ id: 'Q-billing-9001', kind: 'conversation', channel: 'control-pane', words: '3 turn(s)', commit: 'c3d4e5f6a' },
    { id: 'D-T-9003', kind: 'decision', channel: 'helm-chat', words: 'Keep the old layout.', commit: 'a1b2c3d4e' }] });

  const details = wrapper.get('details');

  expect(details.element.open).toBe(false);
  expect(textsOf(details, 'th')).toEqual(['Record', 'Kind', 'Channel', 'Your words', 'Commit']);
  expect(textsOf(details, 'td')).toEqual(['Q-billing-9001', 'conversation', 'control-pane', '3 turn(s)', 'c3d4e5f6a',
    'D-T-9003', 'decision', 'helm-chat', 'Keep the old layout.', 'a1b2c3d4e']);

  details.element.open = true;
  await wrapper.setProps({ view: { ...DAY, day: '2026-11-05' } });
  expect(wrapper.get('details').element.open).toBe(false);
});

test('digestReport__when_the_day_holds_nothing__then_every_section_says_so', async () => {
  const wrapper = await mountDay({ decisions: [], moves: { done: [], started: [], new_and_retired: [] }, next: [],
    write_check: { channels: [], flagged: [] }, details: [] });

  // The report's own seven, whatever stands above it: decisions, the three lanes, Next, the write check, Details.
  expect(textsOf(wrapper, 'p').slice(-7)).toEqual(['none', 'none', 'none', 'none', 'none', 'Your writes in this digest: none. Nothing is flagged.', 'none']);
});
