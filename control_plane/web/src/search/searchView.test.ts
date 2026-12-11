// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordKind, RecordRef, RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { jumpTarget, searchReads, spellingsOf } from './searchView';

function found(id: string, kind: RecordKind): RecordReply {
  return reply(kind, {}, { id });
}

const DECISION_9001: RecordRef = { id: 'D-T-9001', kind: 'decision' };

test.each<[string, string, readonly RecordReply[], RecordRef | null]>([
  ['an id as typed, whose capitals differ from both other spellings', 'Q-Billing-9001', [found('Q-Billing-9001', 'question')],
    { id: 'Q-Billing-9001', kind: 'question' }],
  ['an id typed in lower case', 'd-t-9001', [found('D-T-9001', 'decision')], DECISION_9001],
  ['an id whose first two letters are its only capitals', 'q-billing-9001', [found('Q-billing-9001', 'question')],
    { id: 'Q-billing-9001', kind: 'question' }],
  ['an id pasted with spaces around it', '  D-T-9001 ', [found('D-T-9001', 'decision')], DECISION_9001],
  ['words that match no record id', 'invoices', [found('D-T-9002', 'decision'), found('Q-billing-9003', 'question')], null],
  ['an id that two records match, as typed and with its first letters in capitals: the one as typed', 'q-x-1',
    [found('Q-x-1', 'question'), found('q-x-1', 'question')], { id: 'q-x-1', kind: 'question' }],
  ['an id that two records match, in capitals and with its first letters in capitals: the capitals', 'q-x-1',
    [found('Q-x-1', 'question'), found('Q-X-1', 'question')], { id: 'Q-X-1', kind: 'question' }],
  ['101 letters that grow to 202 in capitals, past what the API takes: the spelling in capitals is not tried', 'ß'.repeat(101),
    [found('SS'.repeat(101), 'question')], null],
])('jumpTarget__when_the_text_is_%s__then_search_opens_the_record_it_names', (_case, text, records, target) => {
  expect(jumpTarget(records, spellingsOf(text))).toEqual(target);
});

test.each<[string, boolean]>([['off', false], ['on', true]])(
  'searchReads__when_the_retired_switch_is_%s__then_the_typed_id_is_asked_for_whether_or_not_its_record_is_retired', (_case, retired) => {
    expect(searchReads('d-t-9001', retired).found).toEqual({ id: ['d-t-9001', 'D-T-9001', 'D-t-9001'], retired: true });
  });
