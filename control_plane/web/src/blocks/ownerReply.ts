// What the answer block offers for one waiting item, and the fields each choice posts; the server's form reader is strict, so these
// are exactly its fields, and words go only with a choice that takes them.
import type { ApiError } from '../api/client';
import type { PreviewView } from '../api/owner';
import { problemSentence } from '../api/problems';
import { isIdToken, isPrToken, type Token } from '../api/tokens';
import type { BtnLook } from '../components/looks';
import {
  ANSWER_HINT, changedLine, NO_BOUND_TEXT_LINE, NOT_OPEN_LINE, NOTHING_WRITTEN_LINE, SPENT_CONFIRM_LINE, VERDICT_HINT,
} from '../ownerSentences';
import type { RecordRef } from '../paths';
import { typeLabel, VERDICT_TYPES, type WaitingItem } from './waitingTypes';

export type Choice = 'approve' | 'answer' | 'partial' | 'ok' | 'no' | 'clarify';
export interface OwnChoice { readonly text: string; readonly choice: Choice; readonly look: BtnLook }
export interface Approval { readonly label: string; readonly text: string; readonly choice: Choice }
export type ReplyOffer =
  | { readonly kind: 'closed'; readonly heading: string; readonly why: string }
  | { readonly kind: 'open'; readonly heading: string; readonly approve?: Approval; readonly ownLabel: string;
      readonly ownChoices: readonly OwnChoice[]; readonly hint: string; readonly binding: string };
export interface PreviewRow { readonly name: string; readonly text?: string; readonly records?: readonly RecordRef[]; readonly files?: readonly string[] }
export interface RefusalNote { readonly heading: string; readonly text: string }

const NO_TAG = 'rec:none';
const NO_RECOMMENDATION_WORDS: readonly string[] = ['', 'none'];
const END_DOTS = /^\.+|\.+$/g;
const CONFIRM_SPENT = 'refused: confirm spent';
const REC_TAG = /rec:[0-9a-f]{8}/g;

export function isVerdict(item: WaitingItem): boolean {
  return VERDICT_TYPES.includes(item.type);
}

function ownSection(item: WaitingItem): WaitingItem['sections'][number] | undefined {
  return item.sections.find((section) => section.name === item.bound_section);
}

/** The bound record's own text, as the approve box shows it. */
export function ownText(item: WaitingItem): readonly Token[] {
  return ownSection(item)?.tokens ?? [];
}

/** Question ids as the records they link to. */
export function questionRefs(ids: readonly string[] | undefined): RecordRef[] {
  return (ids ?? []).map((id) => ({ id, kind: 'question' }));
}

/** The own text is shown and says more than a bare "none": an id or a PR counts as saying something. */
export function hasRecommendation(item: WaitingItem): boolean {
  const own = ownSection(item);
  if (own === undefined) return false;
  if (own.tokens.some((token) => isIdToken(token) || isPrToken(token))) return true;
  const plain = own.tokens.map((token) => ('text' in token ? token.text : '')).join('');
  // Python's strip().strip('.').strip(): the spaces, then the dots at either end, then the spaces again.
  return !NO_RECOMMENDATION_WORDS.includes(plain.trim().replace(END_DOTS, '').trim().toLowerCase());
}

export function replyOffer(item: WaitingItem): ReplyOffer {
  const verdict = isVerdict(item);
  const heading = verdict ? 'Your verdict' : 'Your answer';
  if (item.rec_tag === NO_TAG) return { kind: 'closed', heading, why: NO_BOUND_TEXT_LINE };
  if (verdict && !item.digest_day) return { kind: 'closed', heading, why: NOT_OPEN_LINE };
  const approve: Approval = verdict
    ? { label: 'This decision waits for your approval', text: 'Confirm', choice: 'ok' }
    : { label: 'The team recommends', text: 'Approve', choice: 'approve' };
  const digest = item.digest_day ? ` Digest ${item.digest_day}.` : '';
  return {
    kind: 'open', heading, ...(hasRecommendation(item) ? { approve } : {}),
    ownLabel: verdict ? 'Not right? Say what holds instead, or what is unclear' : 'Or write your own',
    ownChoices: verdict
      ? [{ text: 'Reject with these words', choice: 'no', look: 'primary' }, { text: 'Ask to clarify', choice: 'clarify', look: 'plain' }]
      : [{ text: 'Answer and close', choice: 'answer', look: 'primary' }, { text: 'Send as note, keep open', choice: 'partial', look: 'plain' }],
    hint: verdict ? VERDICT_HINT : ANSWER_HINT,
    binding: `Your answer binds to the "${item.bound_section}" text of ${item.bound_id}, version ${item.rec_tag}. `
      + `If that text changes before you confirm, the write is refused and you see the new text.${digest}`,
  };
}

/** Whether the approve box shows the bound record's own text, so the record need not show that section twice. */
export function boxesOwnText(item: WaitingItem): boolean {
  const offer = replyOffer(item);
  return offer.kind === 'open' && offer.approve !== undefined;
}

/** The record a write lands on: a verdict the decision it binds to, an answer the question shown. */
export function replyTarget(item: WaitingItem): RecordRef {
  return isVerdict(item) ? { id: item.bound_id, kind: item.bound_kind } : { id: item.id, kind: item.kind };
}

export function actionFields(item: WaitingItem, choice: Choice, words: string): Readonly<Record<string, string>> {
  const target: Record<string, string> = isVerdict(item)
    ? { kind: 'verdict', decision_id: item.bound_id, verdict: choice }
    : { kind: 'answer', question_id: item.id, mode: choice };
  return { ...target, rec_tag: item.rec_tag, ...(words ? { words } : {}) };
}

export function previewRows(item: WaitingItem, choice: Choice, view: PreviewView): readonly PreviewRow[] {
  const preview = view.result.preview;
  const released = questionRefs(view.result.released);
  const answered = questionRefs(view.result.answered);
  return [
    { name: 'Item', records: [replyTarget(item)], text: choice },
    { name: 'Type', text: typeLabel(view.waiting_type) },
    { name: 'Bound tag', text: item.rec_tag },
    { name: 'Statement', text: preview?.statement ?? '' },
    { name: 'Answer', text: preview?.answer ?? '' },
    { name: 'Source', text: preview?.source ?? '' },
    ...(released.length > 0 ? [{ name: 'Releases', records: released }] : []),
    ...(answered.length > 0 ? [{ name: 'Answers', records: answered }] : []),
    { name: 'Files', files: preview?.files ?? [] },
  ];
}

/** A spent confirmation and a changed item in the owner pages' words; the CLI names the tag the text has now (bin/harness.py TagChanged). */
export function refusalNote(item: WaitingItem, error: ApiError): RefusalNote {
  if (error.kind === 'refused' && error.reason === CONFIRM_SPENT) return { heading: 'Already used', text: SPENT_CONFIRM_LINE };
  const current = error.kind === 'refused' ? error.reason.match(REC_TAG)?.find((tag) => tag !== item.rec_tag) : undefined;
  if (current) return { heading: 'Not written', text: `${changedLine(item.rec_tag, current)} ${NOTHING_WRITTEN_LINE}` };
  return { heading: '', text: problemSentence(error) };
}
