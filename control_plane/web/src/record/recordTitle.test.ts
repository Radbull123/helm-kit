// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { listedTitle, shownTitle } from './recordTitle';
import { reply } from './replyFixtures';

test.each<[string, RecordReply, string]>([
  ['evidence with a criterion', reply('evidence', { criterion: 'Every invoice carries a yearly number' }), 'Every invoice carries a yearly number'],
  ['an action', reply('action', { kind: 'deploy', target: 'staging' }), 'deploy: staging'],
  ['a decision with its own title and a statement',
    reply('decision', {}, { title: 'Invoices are numbered per year', statement: 'Number invoices per calendar year.' }), 'Invoices are numbered per year'],
  ['a decision with no title and a statement over two lines',
    reply('decision', {}, { statement: 'Number invoices\n per  calendar year' }), 'Number invoices per calendar year'],
  ['a question with neither a title nor a statement', reply('question', {}, { id: 'Q-billing-9001' }), 'Q-billing-9001'],
])('shownTitle__when_the_record_is_%s__then_it_shows_its_title_else_its_statement_else_its_id', (_case, record, title) => {
  expect(shownTitle(record)).toBe(title);
});

const LONGEST_LISTED = 'x'.repeat(220);  // LIST_TITLE_MAX, written out
const LONGEST_LISTED_ASTRAL = '𝔸'.repeat(220);  // 220 characters, 440 UTF-16 units

test.each<[string, string, string]>([
  ['the longest a list shows', LONGEST_LISTED, LONGEST_LISTED],
  ['one character past it', `${LONGEST_LISTED}y`, LONGEST_LISTED],
  ['characters outside the basic plane, one past it', `${LONGEST_LISTED_ASTRAL}𝔸`, LONGEST_LISTED_ASTRAL],
])('listedTitle__when_the_title_is_%s__then_a_list_shows_at_most_220_characters_of_it', (_case, title, listed) => {
  expect(listedTitle(reply('question', {}, { title }))).toBe(listed);
});
