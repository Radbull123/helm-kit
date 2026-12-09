// When a record link opens its card, entered by the link as a screen draws it, inside the reader App.vue provides.
import { enableAutoUnmount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { fakeCardTimers, HOVER_CARD, linkTo, MOUSE, mountLinks, TASK, TASK_ITEM, TASK_REPLY, TASK_ROUTE, TASK_TITLE, TOUCH, waited }
  from '../cards/hoverCardRuns';
import { OPEN_DELAY_MS } from '../composables/useHoverCard';
import { ok, scriptApi } from '../owner/screenRuns';

enableAutoUnmount(afterEach);
beforeEach(fakeCardTimers);
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test('recordLink__when_pointed_at_for_the_open_delay__then_its_card_opens', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);

  await linkTo(wrapper, TASK).trigger('pointerenter', MOUSE);
  await waited(OPEN_DELAY_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
  await vi.waitFor(() => expect(['Task', 'BIL-9001', TASK_TITLE, TASK_ITEM]
    .filter((shown) => !wrapper.get(HOVER_CARD).text().includes(shown))).toEqual([]));
});

test('recordLink__when_pointed_at_for_less_than_the_open_delay__then_no_card_opens_and_nothing_is_read', async () => {
  const sent = scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  const link = linkTo(wrapper, TASK);

  await link.trigger('pointerenter', MOUSE);
  await waited(OPEN_DELAY_MS - 1);
  await link.trigger('pointerleave', MOUSE);
  await waited(OPEN_DELAY_MS);

  expect([wrapper.findAll(HOVER_CARD).length, sent]).toEqual([0, []]);
});

test('recordLink__when_focused_by_keyboard__then_its_card_opens_after_the_delay', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);

  linkTo(wrapper, TASK).element.focus();
  await waited(OPEN_DELAY_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(1);
});

test('recordLink__when_focused_by_a_pointer_press__then_no_card_opens_from_the_focus', async () => {
  scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  const link = linkTo(wrapper, TASK);

  await link.trigger('pointerdown', MOUSE);
  link.element.focus();
  await waited(OPEN_DELAY_MS);

  expect(wrapper.findAll(HOVER_CARD)).toHaveLength(0);
});

test('recordLink__when_touched__then_no_card_opens', async () => {
  const sent = scriptApi({ [TASK_ROUTE]: ok(TASK_REPLY) });
  const wrapper = await mountLinks([TASK]);
  const link = linkTo(wrapper, TASK);

  await link.trigger('pointerenter', TOUCH);
  await link.trigger('pointerdown', TOUCH);
  link.element.focus();
  await waited(OPEN_DELAY_MS);

  expect([wrapper.findAll(HOVER_CARD).length, sent]).toEqual([0, []]);
});
