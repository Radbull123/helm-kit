// An open hover card's rules: what it shows, how it stays and closes, and what it reads; entered by the record link as a
// screen draws it, inside the reader App.vue provides, the API answered path by path.
import { enableAutoUnmount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { api } from '../api/client';
import { problemSentence } from '../api/problems';
import {
  fakeCardTimers, HOVER_CARD, linkTo, LONG_AFTER_MS, mountLinks, MOUSE, pointAt, pressEscape, QUESTION, QUESTION_REPLY, QUESTION_ROUTE,
  QUESTION_TITLE, TASK, TASK_ITEM_TARGET, TASK_REPLY, TASK_ROUTE, TASK_TITLE, waited,
} from '../cards/hoverCardRuns';
import { CLOSE_GRACE_MS, OPEN_DELAY_MS } from '../composables/useHoverCard';
import { NO_ANSWER, ok, scriptApi, type ScriptedReply } from '../owner/screenRuns';
import type { CardTarget } from '../paths';
import { reply } from '../record/replyFixtures';

// openapi-fetch copies globalThis.fetch when a client is made, so this stands first to watch a client made at import time too.
const fetchedInputs = vi.hoisted(() => {
  const inputs: unknown[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (...args: Parameters<typeof fetch>) => {
    inputs.push(args[0]);
    return realFetch(...args);
  };
  return inputs;
});

enableAutoUnmount(afterEach);
beforeEach(fakeCardTimers);
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test('hoverCard__when_opened__then_it_makes_one_get_of_its_record_route_and_nothing_else', async () => {
  const sent = scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  const fetchesBefore = fetchedInputs.length;

  await pointAt(wrapper, TASK);
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain(TASK_TITLE));

  expect(api.GET).toHaveBeenCalledExactlyOnceWith('/api/tasks/{record_id}', expect.objectContaining({ params: { path: { record_id: 'BIL-9001' } } }));
  expect([sent.map((call) => call.route), fetchedInputs.length - fetchesBefore]).toEqual([[TASK_ROUTE], 0]);
});

const NOT_FOUND: ScriptedReply = { status: 404, body: { type: 'about:blank', title: 'Not Found', status: 404 } };
const OPEN_LINK = `${HOVER_CARD} a[target="_blank"]`;

test.each<[string, CardTarget, Readonly<Record<string, ScriptedReply>>, string]>([
  ['a record', QUESTION, { [QUESTION_ROUTE]: ok(QUESTION_REPLY) }, '/questions/Q-billing-9001'],
  ['an acceptance item', TASK_ITEM_TARGET, { [TASK_ROUTE]: ok(TASK_REPLY) }, '/tasks/BIL-9001'],
])('hoverCard__when_open__then_its_open_link_targets_a_new_tab_at_the_page (%s)', async (_case, target, replies, page) => {
  scriptApi(replies);
  const wrapper = await mountLinks([target]);

  await pointAt(wrapper, target);
  const open = await vi.waitFor(() => wrapper.get(OPEN_LINK));

  expect([open.attributes('href'), open.attributes('rel'), open.text()]).toEqual([page, 'noopener', 'Open ↗']);
});

test.each<[string, CardTarget, Readonly<Record<string, ScriptedReply>>]>([
  ['the record route answers 404', QUESTION, { [QUESTION_ROUTE]: NOT_FOUND }],
  ['the task no longer holds the item', { kind: 'acceptance', id: 'AC-billing-9', task: 'BIL-9001' }, { [TASK_ROUTE]: ok(TASK_REPLY) }],
])('hoverCard__when_the_memory_does_not_hold_the_id__then_it_says_not_found (%s)', async (_case, target, replies) => {
  scriptApi(replies);
  const wrapper = await mountLinks([target]);

  await pointAt(wrapper, target);
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain('Not found'));

  expect(wrapper.findAll(`${HOVER_CARD} a`)).toHaveLength(0);
});

test('hoverCard__when_the_server_does_not_answer__then_it_shows_the_screens_server_down_sentence', async () => {
  scriptApi({ [QUESTION_ROUTE]: NO_ANSWER });
  const wrapper = await mountLinks([QUESTION]);

  await pointAt(wrapper, QUESTION);

  // The screens' own sentence for a read with no answer: the card says what a screen says.
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain(problemSentence({ kind: 'server-down' })));
});

test('hoverCard__when_its_link_gets_another_target__then_it_never_shows_the_previous_record', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY), [QUESTION_ROUTE]: ok(QUESTION_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain(TASK_TITLE));

  await wrapper.setProps({ targets: [QUESTION] });
  const shownAtOnce = wrapper.get(HOVER_CARD).text();
  await vi.waitFor(() => expect(wrapper.get(HOVER_CARD).text()).toContain(QUESTION_TITLE));

  expect(shownAtOnce).not.toContain(TASK_TITLE);
});

test('hoverCard__when_the_pointer_moves_from_link_to_card__then_it_stays_open', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);

  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await waited(CLOSE_GRACE_MS - 1);
  await wrapper.get(HOVER_CARD).trigger('pointerenter', MOUSE);
  await waited(LONG_AFTER_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
});

type PressOnCard = (wrapper: VueWrapper) => Promise<void>;
const NO_PRESS: PressOnCard = () => Promise.resolve();
// A mouse press on the card's text focuses it, so focusin follows pointerdown as it does in a browser.
const PRESS_THE_TEXT: PressOnCard = async (wrapper) => {
  const text = await vi.waitFor(() => wrapper.get<HTMLElement>(`${HOVER_CARD} [role="region"]`));
  await text.trigger('pointerdown', MOUSE);
  text.element.focus();
};

test.each<[string, PressOnCard]>([
  ['nothing is pressed', NO_PRESS],
  ['the text of the card is pressed', PRESS_THE_TEXT],
])('hoverCard__when_the_pointer_leaves_link_and_card__then_it_closes_after_the_grace (%s)', async (_case, pressed) => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await wrapper.get(HOVER_CARD).trigger('pointerenter', MOUSE);
  await pressed(wrapper);

  await wrapper.get(HOVER_CARD).trigger('pointerleave', MOUSE);
  await waited(CLOSE_GRACE_MS - 1);
  const openJustBefore = wrapper.findAll(HOVER_CARD).length;
  await waited(1);

  expect([openJustBefore, wrapper.findAll(HOVER_CARD).length]).toEqual([1, 0]);
});

test('hoverCard__when_its_text_was_pressed_and_the_pointer_left_and_came_back_to_the_link__then_it_closes_after_the_pointer_leaves_again', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await wrapper.get(HOVER_CARD).trigger('pointerenter', MOUSE);
  await PRESS_THE_TEXT(wrapper);
  await wrapper.get(HOVER_CARD).trigger('pointerleave', MOUSE);
  await waited(CLOSE_GRACE_MS);  // the card closes and focus goes back to the link
  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(0);

  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await waited(LONG_AFTER_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(0);
});

test('hoverCard__when_a_part_of_it_that_takes_no_focus_was_pressed_and_the_pointer_left__then_keyboard_focus_on_its_link_opens_it', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await wrapper.get(HOVER_CARD).trigger('pointerenter', MOUSE);
  // The card's article takes no focus, so no focusin follows this press to clear the flag.
  const article = await vi.waitFor(() => wrapper.get(`${HOVER_CARD} article`));
  await article.trigger('pointerdown', MOUSE);
  await wrapper.get(HOVER_CARD).trigger('pointerleave', MOUSE);
  await waited(CLOSE_GRACE_MS);
  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(0);

  linkTo(wrapper, TASK).element.focus();
  await waited(OPEN_DELAY_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
});

type FocusInside = (wrapper: VueWrapper) => HTMLElement;
const ON_THE_LINK: FocusInside = (wrapper) => linkTo(wrapper, TASK).element;
const ON_A_LINK_IN_THE_CARD: FocusInside = (wrapper) => wrapper.get<HTMLAnchorElement>(OPEN_LINK).element;

test.each<[string, FocusInside]>([
  ['the link', ON_THE_LINK],
  ['a link inside the card', ON_A_LINK_IN_THE_CARD],
])('hoverCard__when_esc_is_pressed__then_it_closes_and_focus_is_on_the_link (focus on %s)', async (_case, focused) => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await vi.waitFor(() => wrapper.get(OPEN_LINK));

  focused(wrapper).focus();
  pressEscape();
  // Focus stays on the link, so the card is dismissed, not merely closed: the pointer moving off and back on does not reopen it.
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await linkTo(wrapper, TASK).trigger('pointerenter', MOUSE);
  await waited(LONG_AFTER_MS);

  expect([wrapper.findAll(HOVER_CARD).length, document.activeElement === linkTo(wrapper, TASK).element]).toEqual([0, true]);
});

test('hoverCard__when_esc_is_pressed_during_the_grace_after_the_pointer_left__then_pointing_at_the_link_again_opens_it', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await waited(CLOSE_GRACE_MS - 1);

  pressEscape();
  await waited(LONG_AFTER_MS);
  await pointAt(wrapper, TASK);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
});

test('hoverCard__when_esc_is_pressed_with_the_pointer_on_the_card__then_pointing_at_the_link_again_opens_it', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  await pointAt(wrapper, TASK);
  await linkTo(wrapper, TASK).trigger('pointerleave', MOUSE);
  await wrapper.get(HOVER_CARD).trigger('pointerenter', MOUSE);

  // A card taken away from under the pointer sends no pointerleave, so none is triggered here either.
  pressEscape();
  await waited(LONG_AFTER_MS);
  await pointAt(wrapper, TASK);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
});

test('hoverCard__when_a_second_link_opens_its_card__then_the_first_closes', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY), [QUESTION_ROUTE]: ok(QUESTION_REPLY) });
  const wrapper = await mountLinks([TASK, QUESTION]);
  linkTo(wrapper, TASK).element.focus();  // the first card keeps its focus, so only the second card's opening can close it
  await waited(OPEN_DELAY_MS);

  await pointAt(wrapper, QUESTION);

  await vi.waitFor(() => expect(wrapper.findAll(HOVER_CARD).map((card) => card.text().includes(QUESTION_TITLE))).toEqual([true]));
});

const DECISION: CardTarget = { kind: 'decision', id: 'D-T-9001' };
const DECISION_TITLE = 'Invoices are numbered per year';
const DECISION_REPLY = reply('decision', {}, { id: 'D-T-9001', title: DECISION_TITLE,
  statement: 'Number invoices per year, as Q-billing-9001 asked.', mentions: [{ id: 'Q-billing-9001', kind: 'question' }] });
const DECISION_ROUTE = 'GET /api/decisions/{record_id}';

test('hoverCard__when_an_id_inside_it_is_pointed_at__then_no_second_card_opens', async () => {
  scriptApi({ [DECISION_ROUTE]: ok(DECISION_REPLY), [QUESTION_ROUTE]: ok(QUESTION_REPLY) });
  const wrapper = await mountLinks([DECISION]);
  await pointAt(wrapper, DECISION);
  const inner = await vi.waitFor(() => wrapper.get(`${HOVER_CARD} p a`));

  await inner.trigger('pointerenter', MOUSE);
  await waited(OPEN_DELAY_MS);

  const cards = wrapper.findAll(HOVER_CARD);
  expect([cards.length, cards[0]?.text().includes(DECISION_TITLE)]).toEqual([1, true]);
});
