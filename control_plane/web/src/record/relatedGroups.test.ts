// @vitest-environment node
import { expect, test } from 'vitest';
import { groupsOf } from './relatedGroups';
import { relatedRecord, RETIRED_MARK } from './replyFixtures';

test('groupsOf__when_related_records_come_in_any_order__then_they_are_grouped_in_main_s_order_newest_first', () => {
  const related = [
    relatedRecord('tasks', 'BIL-901', null), relatedRecord('mentioned_in', 'A-billing-9001', '2026-03-04T08:00:00Z'),
    relatedRecord('questions', 'Q-billing-9002', '2026-03-05T09:00:00Z'), relatedRecord('questions', 'Q-billing-9001', '2026-03-01T09:00:00Z'),
    relatedRecord('decisions', 'D-T-9001', '2026-03-02T10:15:00Z'),
  ];
  expect(groupsOf(related).map((group) => [group.label, group.items.map((item) => item.id)])).toEqual([
    ['Tasks', ['BIL-901']], ['Questions', ['Q-billing-9002', 'Q-billing-9001']], ['Decisions', ['D-T-9001']],
    ['Mentioned in', ['A-billing-9001']],
  ]);
});

test('groupsOf__when_the_switch_is_off_or_on__then_retired_linked_records_are_left_out_or_kept_and_an_emptied_group_is_dropped', () => {
  const related = [
    relatedRecord('questions', 'Q-billing-9003', '2026-03-03T09:00:00Z'),
    { ...relatedRecord('questions', 'Q-billing-9006', '2026-03-06T09:00:00Z'), fields: RETIRED_MARK },
    { ...relatedRecord('decisions', 'D-L-9005', null), fields: { retired_reason: 'duplicate' } },
  ];
  const shown = (showRetired: boolean) => groupsOf(related, showRetired).map((group) => [group.label, group.items.map((item) => item.id)]);
  expect([shown(false), shown(true)]).toEqual([
    [['Questions', ['Q-billing-9003']]],
    [['Questions', ['Q-billing-9006', 'Q-billing-9003']], ['Decisions', ['D-L-9005']]],
  ]);
});
