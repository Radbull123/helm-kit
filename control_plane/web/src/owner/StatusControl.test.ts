// The status control alone, as a card or a task page holds it: what it offers, what it emits, and how the keyboard leaves it.
import { flushPromises, mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import StatusControl from './StatusControl.vue';

const TRIGGER = 'button[aria-haspopup="dialog"]';
const STATUS_BUTTONS = '[role="dialog"] button';

async function openedControl() {
  const wrapper = mount(StatusControl, { props: { recordId: 'BIL-9201', status: 'in_progress' }, attachTo: document.body });
  await wrapper.find(TRIGGER).trigger('click');
  await flushPromises();
  return wrapper;
}

test('statusControl__when_opened__then_focus_is_on_the_first_status_it_may_move_to_and_every_status_is_offered_but_the_current_one', async () => {
  const wrapper = await openedControl();

  const offered = wrapper.findAll(STATUS_BUTTONS).map((button) => [button.text(), button.attributes('disabled') === undefined]);
  expect({ focused: document.activeElement === wrapper.find(STATUS_BUTTONS).element, offered }).toEqual({ focused: true, offered: [
    ['pending', true], ['in progress (now)', false], ['blocked', true], ['done', true], ['retired', true]] });
  wrapper.unmount();
});

test('statusControl__when_escape_is_pressed__then_nothing_is_chosen_and_focus_is_back_on_its_trigger', async () => {
  const wrapper = await openedControl();

  await wrapper.find(STATUS_BUTTONS).trigger('keydown', { key: 'Escape' });

  expect({ emitted: wrapper.emitted('choose'), open: wrapper.find('[role="dialog"]').exists(), onTrigger: document.activeElement === wrapper.find(TRIGGER).element })
    .toEqual({ emitted: undefined, open: false, onTrigger: true });
  wrapper.unmount();
});
