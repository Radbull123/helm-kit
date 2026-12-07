// @vitest-environment node
import { expect, test } from 'vitest';
import type { AcceptanceRef, NamedIds, RecordRef } from '../api/resources';
import { partsOf, type PrLinking, type TextPart } from './recordParts';

const QUESTION: RecordRef = { id: 'Q-billing-9001', kind: 'question' };
const DECISION: RecordRef = { id: 'D-T-9001', kind: 'decision' };
const ITEM: AcceptanceRef = { id: 'AC-billing-1', task: 'BIL-9001' };
const NAMED: NamedIds = { mentions: [QUESTION, DECISION], acceptance_mentions: [ITEM] };
const NAMES_NOTHING: NamedIds = { mentions: [], acceptance_mentions: [] };
const PR_BASE = 'https://example.invalid/acme/pull/';
const WITH_BASE: PrLinking = { prUrlBase: PR_BASE, prRepoName: 'acme/app' };
const NO_BASE: PrLinking = { prUrlBase: null, prRepoName: 'acme/app' };
const ODD_REPO: PrLinking = { prUrlBase: PR_BASE, prRepoName: 'acme.app+web' };
const PR_12: TextPart = { kind: 'pr', text: '#12', href: `${PR_BASE}12` };

function text(value: string): TextPart {
  return { kind: 'text', text: value };
}

function record(ref: RecordRef): TextPart {
  return { kind: 'record', text: ref.id, ref };
}

test.each<[string, string, readonly TextPart[]]>([
  ['a known id', 'See Q-billing-9001.', [text('See '), record(QUESTION), text('.')]],
  ['an id-shaped unknown id', 'See Q-billing-9002.', [text('See Q-billing-9002.')]],
  ['a known id inside a longer word, before it', 'xQ-billing-9001', [text('xQ-billing-9001')]],
  ['a known id inside a longer word, after it', 'Q-billing-90012', [text('Q-billing-90012')]],
  ['a known id directly after a Cyrillic letter', 'питанняQ-billing-9001', [text('питанняQ-billing-9001')]],
  ['two known ids side by side', 'D-T-9001 Q-billing-9001', [record(DECISION), text(' '), record(QUESTION)]],
  ['an empty text', '', []],
])('partsOf__when_the_text_holds_%s__then_only_the_records_mentions_lists_are_linked', (_case, written, parts) => {
  expect(partsOf(written, NAMED, NO_BASE)).toEqual(parts);
});

test.each<[string, string, PrLinking, readonly TextPart[]]>([
  ['#12 after a space, with a base', 'see #12', WITH_BASE, [text('see '), PR_12]],
  ['#12 with no base', 'see #12', NO_BASE, [text('see #12')]],
  ['the repo name and #12, with a base', 'acme/app#12', WITH_BASE, [text('acme/app'), PR_12]],
  ['&#12', '&#12', WITH_BASE, [text('&#12')]],
  ['abc#12', 'abc#12', WITH_BASE, [text('abc#12')]],
  ['#12 directly after a Cyrillic letter', 'рішення#12', WITH_BASE, [text('рішення#12')]],
  ['#12 directly before a Cyrillic letter', '#12рік', WITH_BASE, [text('#12рік')]],
  ['a repo name with regex characters and #12', 'acme.app+web#12', ODD_REPO, [text('acme.app+web'), PR_12]],
  ['a look-alike of that repo name and #12', 'acmeXappweb#12', ODD_REPO, [text('acmeXappweb#12')]],
])('partsOf__when_the_text_holds_%s__then_a_pr_is_linked_only_with_a_base', (_case, written, linking, parts) => {
  expect(partsOf(written, NAMES_NOTHING, linking)).toEqual(parts);
});

test('partsOf__when_a_text_names_an_acceptance_id_the_reply_names__then_it_is_a_link_part_with_its_task', () => {
  expect(partsOf('Done when AC-billing-1 holds.', NAMED, NO_BASE))
    .toEqual([text('Done when '), { kind: 'acceptance', text: 'AC-billing-1', ref: ITEM }, text(' holds.')]);
});

test('partsOf__when_an_acceptance_id_is_not_named__then_it_stays_text', () => {
  expect(partsOf('Done when AC-billing-2 holds.', NAMED, NO_BASE)).toEqual([text('Done when AC-billing-2 holds.')]);
});
