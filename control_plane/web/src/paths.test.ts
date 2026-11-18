import { expect, test } from 'vitest';
import { boardPath, questionsPath, recordPath } from './paths';

const RESERVED = 'a b/c&d';

test('paths__when_a_name_has_reserved_characters__then_it_stays_one_segment_or_value', () => {
  expect([boardPath(RESERVED), questionsPath(RESERVED), recordPath({ id: RESERVED, kind: 'question' })])
    .toEqual(['/modules/a%20b%2Fc%26d/board', '/questions?module=a%20b%2Fc%26d', '/questions/a%20b%2Fc%26d']);
});
