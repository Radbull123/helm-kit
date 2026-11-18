import { expect, test } from 'vitest';
import { waited } from './waitingRows';

const TODAY = new Date(2026, 10, 18, 15, 30);  // a local afternoon, 18 November 2026

test.each([
  ['2026-11-18', 'today'],
  ['2026-11-17', '1 day'],
  ['2026-11-16', '2 days'],
  ['', ''],
])('waited__when_created_on_%s__then_it_reads_%s', (created, text) => {
  expect(waited(created, TODAY)).toBe(text);
});
