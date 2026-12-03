// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordKind, RecordRef, RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { jumpTarget, spellingsOf } from './searchView';

function found(id: string, kind: RecordKind): RecordReply {
  return reply(kind, {}, { id });
}

test.each<[string, string, readonly RecordReply[], RecordRef | null]>([
  ['an id as typed', 'D-T-9001', [found('D-T-9001', 'decision')], { id: 'D-T-9001', kind: 'decision' }],
  ['an id typed in lower case', 'd-t-9001', [found('D-T-9001', 'decision')], { id: 'D-T-9001', kind: 'decision' }],
  ['an id whose first two letters are its only capitals', 'q-billing-9001', [found('Q-billing-9001', 'question')],
    { id: 'Q-billing-9001', kind: 'question' }],
  ['an id pasted with spaces around it', '  D-T-9001 ', [found('D-T-9001', 'decision')], { id: 'D-T-9001', kind: 'decision' }],
  ['words that are no id', 'invoices', [], null],
])('jumpTarget__when_the_text_is_%s__then_search_opens_the_record_it_names', (_case, text, records, target) => {
  expect(jumpTarget(records, spellingsOf(text))).toEqual(target);
});
