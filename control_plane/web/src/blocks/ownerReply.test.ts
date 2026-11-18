import { expect, test } from 'vitest';
import type { ApiError } from '../api/client';
import type { PreviewView } from '../api/owner';
import { actionFields, previewRows, refusalNote, replyOffer, type Choice } from './ownerReply';
import type { WaitingItem } from './waitingTypes';

function item(changes: Partial<WaitingItem>): WaitingItem {
  return {
    type: 'decision', id: 'D-CTO-0007', kind: 'decision', bound_id: 'D-CTO-0007', bound_kind: 'decision', rec_tag: 'rec:dd0a9124',
    bound_section: 'Decision', module: 'billing', status: 'pending-review', priority: null, created: '2026-11-05',
    title: 'Archive paid invoices after a year', sections: [{ name: 'Decision', tokens: [{ text: 'Archive after a year.' }] }],
    digest_day: '2026-11-05', held_decision: '', held_statement: '', ...changes,
  };
}

const QUESTION = item({ type: 'owner-question', id: 'Q-billing-0006', kind: 'question', bound_id: 'Q-billing-0006', bound_kind: 'question',
  bound_section: 'What the team would do', digest_day: '' });

// An escalation waits as the question it is bound to: the answer lands on the question shown, never on the escalation's own id.
const ESCALATED = item({ type: 'escalation', id: 'Q-billing-0009', kind: 'question', bound_id: 'E-billing-0003', bound_kind: 'escalation',
  bound_section: 'Recommendation', digest_day: '' });

test.each<[string, WaitingItem, Choice, string, Record<string, string>]>([
  ['an approval', QUESTION, 'approve', '', { kind: 'answer', question_id: 'Q-billing-0006', mode: 'approve', rec_tag: 'rec:dd0a9124' }],
  ['an answer', QUESTION, 'answer', 'By email.', { kind: 'answer', question_id: 'Q-billing-0006', mode: 'answer', rec_tag: 'rec:dd0a9124', words: 'By email.' }],
  ['an approval of an escalation', ESCALATED, 'approve', '', { kind: 'answer', question_id: 'Q-billing-0009', mode: 'approve', rec_tag: 'rec:dd0a9124' }],
  ['a note', QUESTION, 'partial', 'Ask first.', { kind: 'answer', question_id: 'Q-billing-0006', mode: 'partial', rec_tag: 'rec:dd0a9124', words: 'Ask first.' }],
  ['an ok', item({}), 'ok', '', { kind: 'verdict', decision_id: 'D-CTO-0007', verdict: 'ok', rec_tag: 'rec:dd0a9124' }],
  ['a rejection of a held default', item({ type: 'held-default', id: 'Q-billing-0002', kind: 'question', bound_id: 'D-CTO-0003' }), 'no', 'Twice.',
    { kind: 'verdict', decision_id: 'D-CTO-0003', verdict: 'no', rec_tag: 'rec:dd0a9124', words: 'Twice.' }],
  ['a call to clarify', item({}), 'clarify', 'Which year?', { kind: 'verdict', decision_id: 'D-CTO-0007', verdict: 'clarify', rec_tag: 'rec:dd0a9124', words: 'Which year?' }],
])('actionFields__when_the_owner_chooses_%s__then_it_posts_the_target_its_type_binds_to', (_case, waiting, choice, words, fields) => {
  expect(actionFields(waiting, choice, words)).toEqual(fields);
});

test.each([
  ['bound to no text', item({ rec_tag: 'rec:none' }), "No bound text to approve: answer this one in Helm's chat."],
  ['a verdict no digest lists yet', item({ digest_day: '' }), "Not open yet. A verdict becomes possible when Helm's next daily digest lists this decision."],
])('replyOffer__when_the_item_is_%s__then_it_offers_no_form_and_says_why', (_case, waiting, why) => {
  expect(replyOffer(waiting)).toEqual({ kind: 'closed', heading: 'Your verdict', why });
});

test.each([
  ['no own section', item({ sections: [] }), false],
  ['"None."', item({ sections: [{ name: 'Decision', tokens: [{ text: 'None.' }] }] }), false],
  ['" none "', item({ sections: [{ name: 'Decision', tokens: [{ text: ' none ' }] }] }), false],
  ['". . none", whose inner dot stays', item({ sections: [{ name: 'Decision', tokens: [{ text: '. . none' }] }] }), true],
  ['words', item({}), true],
  ['an id alone', item({ sections: [{ name: 'Decision', tokens: [{ id: 'D-T-0001', kind: 'decision' }] }] }), true],
])('replyOffer__when_the_own_text_is_%s__then_approve_is_offered_only_for_more_than_none', (_case, waiting, offered) => {
  const offer = replyOffer(waiting);
  expect(offer.kind === 'open' && offer.approve !== undefined).toBe(offered);
});

const PREVIEW: PreviewView = {
  result: { status: 'preview', rec_tag: 'rec:dd0a9124', current_rec_tag: '', reason: '', echo: '', records: [], commits: [], released: [], answered: [],
            preview: { statement: 'ok', answer: '', files: ['decisions/D-CTO-0007.md'], source: 'Mira via control plane' } },
  confirm: 'token', waiting_type: 'decision',
};

test.each([
  ['no released or answered questions', PREVIEW, ['Item', 'Type', 'Bound tag', 'Statement', 'Answer', 'Source', 'Files']],
  ['a released question', { ...PREVIEW, result: { ...PREVIEW.result, released: ['Q-billing-0002'] } },
    ['Item', 'Type', 'Bound tag', 'Statement', 'Answer', 'Source', 'Releases', 'Files']],
])('previewRows__when_the_preview_has_%s__then_releases_and_answers_show_only_when_given', (_case, view, names) => {
  expect(previewRows(item({}), 'ok', view).map((row) => row.name)).toEqual(names);
});

// The CLI's reason for a text that changed after it was shown (bin/harness.py TagChanged), as the server's 409 carries it.
const CHANGED = 'refused: D-CTO-0007 changed after the page showed it: you saw rec:dd0a9124; it is now rec:51ab66d6. Reload and read it again';

test.each<[string, ApiError, string, readonly string[]]>([
  ['its confirmation was spent', { kind: 'refused', reason: 'refused: confirm spent' }, 'Already used', ['already used', 'Waiting for you']],
  ['the item changed', { kind: 'refused', reason: CHANGED }, 'Not written', ['You saw rec:dd0a9124', 'it is now rec:51ab66d6', 'Nothing was written']],
  ['the login no longer vouches for it', { kind: 'refused', reason: 'refused: csrf' }, '', ['refused', 'csrf']],
])('refusalNote__when_a_write_is_refused_because_%s__then_it_says_what_happened', (_case, error, heading, carried) => {
  const note = refusalNote(item({}), error);
  expect([note.heading, carried.filter((part) => !note.text.includes(part))]).toEqual([heading, []]);
});
