// A task's board card and a record's hover card, drawn as the board and the hover card draw them: a Brief block shows exactly
// when the record carries a brief, its text or the note on why it cannot be shown.
import { mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { createMemoryHistory } from 'vue-router';
import type { RecordReply } from '../api/resources';
import { taskCard, type CardModel } from '../cards/cardOf';
import { glanceOf } from '../cards/glanceOf';
import { BRIEF_BLOCK, MISSING_FILE_BRIEF, reply, SHOWN_BRIEF, SHOWN_LINE } from '../record/replyFixtures';
import { createAppRouter } from '../router';
import Card from './Card.vue';

function task(brief: RecordReply['brief']): RecordReply {
  return reply('task', { acceptance: ['AC-billing-1: Every invoice carries a yearly number'] }, { title: 'Number invoices per year', brief });
}

function question(brief: RecordReply['brief']): RecordReply {
  return reply('question', {}, { title: 'Who signs the invoice?', sections: [{ name: 'Question', text: 'Which desk?' }], brief });
}

function hoverCardOf(record: RecordReply): CardModel {
  const glance = glanceOf({ kind: record.kind, id: record.id }, record, undefined);
  if (glance.state !== 'found') throw new Error(`no hover card for ${record.id}`);
  return glance.card;
}

test.each<[string, CardModel, boolean, readonly string[] | null]>([
  ['a task board card with a shown brief', taskCard(task(SHOWN_BRIEF)), false, ['Brief', SHOWN_LINE]],
  ['a question hover card with a shown brief', hoverCardOf(question(SHOWN_BRIEF)), true, ['Brief', SHOWN_LINE]],
  ['a task board card with an unresolved brief', taskCard(task(MISSING_FILE_BRIEF)), false, ['Brief', MISSING_FILE_BRIEF.file, MISSING_FILE_BRIEF.anchor]],
  ['a question hover card with an unresolved brief', hoverCardOf(question(MISSING_FILE_BRIEF)), true,
    ['Brief', MISSING_FILE_BRIEF.file, MISSING_FILE_BRIEF.anchor]],
  ['a task board card with no brief', taskCard(task(null)), false, null],
])('card__when_drawn_as_%s__then_it_shows_one_brief_block_naming_it_else_none', async (_case, card, scrolling, named) => {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');

  const blocks = mount(Card, { props: { card, scrolling }, global: { plugins: [router] } }).findAll(BRIEF_BLOCK).map((block) => block.text());

  // No block when the record carries no brief; otherwise exactly one, missing none of the parts it must name.
  expect(blocks.map((text) => (named ?? []).filter((part) => !text.includes(part)))).toEqual(named === null ? [] : [[]]);
});
