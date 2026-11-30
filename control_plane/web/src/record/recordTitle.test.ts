// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { shownTitle } from './recordTitle';
import { reply } from './replyFixtures';

test.each<[string, RecordReply, string]>([
  ['evidence with a criterion', reply('evidence', { criterion: 'Every invoice carries a yearly number' }), 'Every invoice carries a yearly number'],
  ['an action', reply('action', { kind: 'deploy', target: 'staging' }), 'deploy: staging'],
  ['a decision with its own title', reply('decision', {}, { title: 'Invoices are numbered per year' }), 'Invoices are numbered per year'],
  ['a question that writes no title', reply('question', {}, { id: 'Q-billing-9001' }), 'Q-billing-9001'],
])('shownTitle__when_the_record_is_%s__then_it_shows_main_s_title', (_case, record, title) => {
  expect(shownTitle(record)).toBe(title);
});
