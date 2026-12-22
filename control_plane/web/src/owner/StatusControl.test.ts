// The status control alone, as a card or a task page holds it: what it offers, what it emits, and how the keyboard leaves it.
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, test } from 'vitest';
import StatusControl from './StatusControl.vue';

enableAutoUnmount(afterEach);

const TRIGGER = 'button[aria-haspopup="dialog"]';
const STATUS_BUTTONS = '[role="dialog"] button';

async function openedControl(status: string) {
  const wrapper = mount(StatusControl, { props: { recordId: 'BIL-9201', status }, attachTo: document.body });
  await wrapper.find(TRIGGER).trigger('click');
  await flushPromises();
  return wrapper;
}

test('statusControl__when_opened__then_focus_lands_on_the_first_status_it_may_move_to', async () => {
  const cases = [
    { status: 'in_progress', firstMove: 'pending' },
    { status: 'pending', firstMove: 'in progress' },
  ];

  for (const { status, firstMove } of cases) {
    await openedControl(status);
    expect(document.activeElement?.textContent?.trim()).toBe(firstMove);
  }
});

test('statusControl__when_opened__then_the_current_status_is_not_offered', async () => {
  const wrapper = await openedControl('in_progress');

  const offered = wrapper.findAll(STATUS_BUTTONS).map((button) => [button.text(), button.attributes('disabled') === undefined]);
  expect(offered).toEqual([
    ['pending', true], ['in progress (now)', false], ['blocked', true], ['done', true], ['retired', true]]);
});

test('statusControl__when_escape_is_pressed__then_nothing_is_chosen_and_focus_is_back_on_its_trigger', async () => {
  for (const focused of [STATUS_BUTTONS, TRIGGER]) {
    const wrapper = await openedControl('in_progress');
    wrapper.find<HTMLButtonElement>(focused).element.focus();

    await wrapper.find(focused).trigger('keydown', { key: 'Escape' });

    expect({ focused, emitted: wrapper.emitted('choose'), open: wrapper.find('[role="dialog"]').exists(), onTrigger: document.activeElement === wrapper.find(TRIGGER).element })
      .toEqual({ focused, emitted: undefined, open: false, onTrigger: true });
  }
});

test('statusControl__when_disabled_and_its_trigger_is_clicked__then_no_panel_opens_and_the_trigger_is_aria_disabled', async () => {
  const wrapper = mount(StatusControl, { props: { recordId: 'BIL-9201', status: 'in_progress', disabled: true }, attachTo: document.body });

  await wrapper.find(TRIGGER).trigger('click');
  await flushPromises();

  expect({ open: wrapper.find('[role="dialog"]').exists(), ariaDisabled: wrapper.find(TRIGGER).attributes('aria-disabled') })
    .toEqual({ open: false, ariaDisabled: 'true' });
});
