// @vitest-environment node
import { expect, test } from 'vitest';
import { groupsOf } from './relatedGroups';
import { relatedRecord } from './replyFixtures';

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

test('groupsOf__when_a_question_was_revised_after_a_newer_one_was_asked__then_the_newest_by_the_created_date_is_still_first', () => {
  const askedFirst = { ...relatedRecord('questions', 'Q-billing-9001', '2026-03-09T09:00:00Z'), created_at: '2026-03-01T09:00:00Z' };
  const askedLater = { ...relatedRecord('questions', 'Q-billing-9002', '2026-03-05T09:00:00Z'), created_at: '2026-03-05T09:00:00Z' };

  expect(groupsOf([askedFirst, askedLater])[0]?.items.map((item) => item.id)).toEqual(['Q-billing-9002', 'Q-billing-9001']);
});
