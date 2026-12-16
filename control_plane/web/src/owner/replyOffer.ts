// What the reply form may offer for a target, whether a record has anything to offer while the server cannot be asked, the exact
// fields each choice posts and the rows its confirm step shows: the server's rules, read here in one place.
import type { CliPreview, CliResult, PreviewForm, ReplyTargetReply } from '../api/owner';
import type { RecordSummary, WaitingEntry } from '../api/resources';
import type { components } from '../api/types.gen';
import { isOpenQuestion } from '../lists/recordGroups';

type AnswerForm = components['schemas']['AnswerForm'];
type VerdictForm = components['schemas']['VerdictForm'];
export type AnswerChoice = AnswerForm['mode'];
export type VerdictChoice = VerdictForm['verdict'];
export type ReplyChoice = AnswerChoice | VerdictChoice;
type DistributiveOmit<Union, Key extends PropertyKey> = Union extends unknown ? Omit<Union, Key> : never;
/** What a choice posts before the login's CSRF token, and on a write the confirm token, are added. */
export type ActionFields = DistributiveOmit<PreviewForm, 'csrf'>;
export type ClosedReason = 'no-bound-text' | 'not-open';
export type ReplyOffer =
  | { readonly open: false; readonly reason: ClosedReason }
  | { readonly open: true; readonly approve: ReplyChoice | null; readonly own: readonly [ReplyChoice, ReplyChoice] };

export interface ConfirmRow {
  readonly name: string;
  readonly value: string;
}

const NO_TAG = 'rec:none';  // memory/rectag.py's NO_TAG: the bound section is empty, so nothing binds
const VERDICT_CHOICES: readonly ReplyChoice[] = ['ok', 'no', 'clarify'];
const WORDLESS_CHOICES: readonly ReplyChoice[] = ['approve', 'ok'];  // owner/forms.py's WORDLESS_CHOICES
const VERDICT_OWN: readonly [VerdictChoice, VerdictChoice] = ['no', 'clarify'];
const ANSWER_OWN: readonly [AnswerChoice, AnswerChoice] = ['answer', 'partial'];
/** How the confirm rows and the result list several ids. */
export const LIST_SEPARATOR = ', ';
const NOTHING_SAID: CliPreview = { statement: '', answer: '', files: [], source: '' };
// The type names the old Waiting page used: the words are the screen's, the types the API's.
const TYPE_LABELS: Readonly<Record<ReplyTargetReply['type'], string>> = {
  escalation: 'Escalation', 'held-default': 'Held default', 'lead-answer': 'Lead answer', 'owner-question': 'Owner question',
  'helm-question': 'Helm question', decision: 'Decision', 'open-question': 'Open question',
};

function isVerdictChoice(choice: ReplyChoice): choice is VerdictChoice {
  return VERDICT_CHOICES.includes(choice);
}

export function takesWords(choice: ReplyChoice): boolean {
  return !WORDLESS_CHOICES.includes(choice);
}

// The first matching row decides: no bound text, then a verdict no digest has opened, then what the team recommends.
export function replyOffer(target: ReplyTargetReply): ReplyOffer {
  if (target.rec_tag === NO_TAG) return { open: false, reason: 'no-bound-text' };
  if (target.verdict && target.digest_day === null) return { open: false, reason: 'not-open' };
  const approve: ReplyChoice = target.verdict ? 'ok' : 'approve';
  return { open: true, approve: target.recommends ? approve : null, own: target.verdict ? VERDICT_OWN : ANSWER_OWN };
}

// A verdict is on the bound decision, an answer on the question shown, as the pages' forms posted them.
export function actionFields(target: ReplyTargetReply, choice: ReplyChoice, words: string): ActionFields {
  const typed = takesWords(choice) ? { words } : {};
  if (isVerdictChoice(choice)) return { kind: 'verdict', decision_id: target.bound_id, verdict: choice, rec_tag: target.rec_tag, ...typed };
  return { kind: 'answer', question_id: target.id, mode: choice, rec_tag: target.rec_tag, ...typed };
}

// The confirm page's rows: Releases and Answers only when the dry run names some.
export function previewRows(target: ReplyTargetReply, choice: ReplyChoice, result: CliResult): readonly ConfirmRow[] {
  const said = result.preview ?? NOTHING_SAID;
  const targetId = isVerdictChoice(choice) ? target.bound_id : target.id;
  const lists: readonly ConfirmRow[] = [
    { name: 'Releases', value: result.released.join(LIST_SEPARATOR) },
    { name: 'Answers', value: result.answered.join(LIST_SEPARATOR) },
  ];
  return [
    { name: 'Item', value: `${targetId} · ${choice}` },
    { name: 'Type', value: TYPE_LABELS[target.type] },
    { name: 'Bound tag', value: target.rec_tag },
    { name: 'Statement', value: said.statement },
    { name: 'Answer', value: said.answer },
    { name: 'Source', value: said.source },
    ...lists.filter((row) => row.value !== ''),
    { name: 'Files', value: said.files.join(LIST_SEPARATOR) },
  ];
}

/** owner_target's admission rule (services/waiting.py), written again here: used only to say why there is no form while the
 * server cannot be asked; once it can, its target read alone decides. An escalation is open too, hence the kind. */
export function ownerDecides(record: RecordSummary, waiting: readonly WaitingEntry[]): boolean {
  return waiting.some((entry) => entry.record.id === record.id || entry.bound.id === record.id)
    || (record.kind === 'question' && isOpenQuestion(record));
}
