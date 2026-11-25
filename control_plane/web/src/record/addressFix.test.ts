// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { replacementPath, type AskedRecord } from './addressFix';
import { reply } from './replyFixtures';

const DECISION = reply('decision', {}, { id: 'D-T-9001' });

test.each<[string, RecordReply, AskedRecord, string | null]>([
  ['asked under its own collection', DECISION, { collection: 'decisions', id: 'D-T-9001' }, null],
  ['asked under another kind\'s collection', DECISION, { collection: 'tasks', id: 'D-T-9001' }, '/decisions/D-T-9001'],
  ['still the previous record while the next loads', DECISION, { collection: 'tasks', id: 'Q-billing-9001' }, null],
])('replacementPath__when_the_record_shown_is_%s__then_the_address_moves_only_to_its_own', (_case, shown, asked, path) => {
  expect(replacementPath(shown, asked)).toBe(path);
});
