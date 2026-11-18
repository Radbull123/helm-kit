import { expect, test } from 'vitest';
import { boardPath, questionsPath } from './paths';

const RESERVED = 'a b/c&d';

test('paths__when_a_module_name_has_reserved_characters__then_it_stays_one_value', () => {
  expect([boardPath(RESERVED), questionsPath(RESERVED)]).toEqual(['/modules/a%20b%2Fc%26d/board', '/questions?module=a%20b%2Fc%26d']);
});
