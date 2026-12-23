// What the reply form may offer for a target, the exact fields each choice posts, the server's rules read here in one place; and the
// rows it shows of a reply: in sight what is decided and what is said, in Details the rest.
import type { CliPreview, CliResult, PreviewForm, ReplyTargetReply } from '../api/owner';
import type { components } from '../api/types.gen';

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
const LIST_SEPARATOR = ', ';
const NOTHING_SAID: CliPreview = { statement: '', answer: '', bottom_line: '', files: [], source: '' };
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

const WORDLESS_ANSWERS: Readonly<Partial<Record<ReplyChoice, string>>> = { approve: 'Yes, as the team recommends', ok: 'Yes, as it stands' };
const ANSWER_ROW_NAMES: Readonly<Record<ReplyChoice, string>> = {
  approve: 'Your answer', answer: 'Your answer', partial: 'Your note; the question stays open', ok: 'Your verdict', no: 'Your words replace it',
  clarify: 'Your narrower rule replaces it',
};

function withValue(rows: readonly ConfirmRow[]): readonly ConfirmRow[] {
  return rows.filter((row) => row.value !== '');
}

// An answer's statement as the CLI words it: what he said, then the tag of the text he answered and, for an approval or an option's letter, its words.
const ANSWER_STATEMENT = /^(.*?) → answers .*?\(rec:[0-9a-f]{8}\)(?:: (.*))?$/s;

/** What the owner decides on, what he says to it, and the other records that settles. Words of his own are shown whole, whatever they
 * quote; a single letter is shown as the option it names, whose text the CLI writes after the tag. An answer's statement without the
 * page's own tag is of an answer already saved to an earlier text, which this one finishes: that answer is shown, and not the text the
 * page shows now. A verdict's statement is his words alone, which may quote such a statement. */
export function shownRows(target: ReplyTargetReply, choice: ReplyChoice, words: string, result: CliResult): readonly ConfirmRow[] {
  const statement = result.preview?.statement ?? '';
  const [, option] = statement.split(`(${target.rec_tag}): `);
  const saved = isVerdictChoice(choice) || statement.includes(`(${target.rec_tag})`) ? null : ANSWER_STATEMENT.exec(statement);
  return withValue([
    { name: 'You decide on', value: target.recommends && !saved ? target.bound_text : '' },
    { name: ANSWER_ROW_NAMES[choice], value: takesWords(choice) && words.length > 1 ? words : saved ? saved[2] ?? saved[1] ?? '' : WORDLESS_ANSWERS[choice] ?? option ?? words },
    { name: 'In short', value: result.preview?.bottom_line ?? '' },
    { name: 'Releases', value: result.released.join(LIST_SEPARATOR) },
    { name: 'Answers', value: result.answered.join(LIST_SEPARATOR) },
  ]);
}

const COMMAND_WORDS_ROW = "The command's own words (follow the advice above)";

/** What the CLI said it did, in its own words; the page's sentence replaces the advice they may end with. */
export function resultRows({ records, echo, reason }: CliResult): readonly ConfirmRow[] {
  return withValue([
    { name: 'Commits', value: records.map(({ step, id, commit }) => `${step} ${id} ${commit}`).join(LIST_SEPARATOR) },
    { name: 'Helm will post', value: echo },
    { name: COMMAND_WORDS_ROW, value: reason },
  ]);
}

/** The codes behind a confirm step. */
export function previewRows(target: ReplyTargetReply, choice: ReplyChoice, result: CliResult): readonly ConfirmRow[] {
  const said = result.preview ?? NOTHING_SAID;
  const targetId = isVerdictChoice(choice) ? target.bound_id : target.id;
  return [
    { name: 'Item', value: `${targetId} · ${choice}` },
    { name: 'Type', value: TYPE_LABELS[target.type] },
    { name: 'Bound tag', value: target.rec_tag },
    { name: 'Statement', value: said.statement },
    { name: 'Answer', value: said.answer },
    { name: 'Source', value: said.source },
    { name: 'Files', value: said.files.join(LIST_SEPARATOR) },
  ];
}
