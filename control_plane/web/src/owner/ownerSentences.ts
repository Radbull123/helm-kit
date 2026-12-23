// What the owner screens say when the API refuses: one sentence per reason, naming what to do next, written here; the CLI's reason
// and the chat's refusals come from the server in `detail`. The unlock sentences are the ones the old server unlock page wrote.
import type { ApiProblem, ReplyResult } from '../api/client';
import type { ChecklistClick, CliResult, ReplyTargetReply, StatusMove } from '../api/owner';
import { problemSentence } from '../api/problems';
import type { components } from '../api/types.gen';
import type { ClosedReason, ReplyChoice } from './replyOffer';

/** The checks an owner route names when it refuses, as the generated document states them. */
export type RefusalReason = NonNullable<components['schemas']['Problem']['reason']>;
/** The chat's refusals carry their own sentence in `detail`, which the chat panel shows; no owner screen writes one for them. */
const CHAT_REASONS = ['chat not open', 'chat worker', 'turn running', 'conversation full', 'not written'] as const;
type ChatReason = (typeof CHAT_REASONS)[number];
type GateReason = Exclude<RefusalReason, 'cli' | ChatReason>;
const CHAT_REASON_SET: ReadonlySet<string> = new Set(CHAT_REASONS);

export const CODE_EXAMPLE = '7R2K-9DPA-M4QX-H1TB';
const SPENT_CODE_LINE = 'This code was used or has expired: run harness web unlock again.';
const RELOAD_LINE = 'The Control Plane could not read this request. Reload the page and try again.';
const NOTHING_WRITTEN_LINE = 'Nothing was written.';
// How the CLI's reason says its commit may have landed (git failed after the memory's head moved).
const MAY_BE_WRITTEN_MARK = 'may be written';
// Reasons that already say what became of the write, or that nobody can know it: the page adds no claim of its own to them.
const SAYS_WHAT_BECAME = [MAY_BE_WRITTEN_MARK, 'nothing was written', 'nothing is known', 'did not finish in time'];
// Said when the CLI refuses a reply as stale: its own words name tags, or ask for a reload, which would drop what the owner typed.
const REPLY_CHANGED_LINE = 'The text you reply to, or what your reply would record, changed after you saw it, so nothing was written. '
  + 'Send it again: you see both as they are now before anything is written.';
export const NO_ANSWER_LINE = "The Control Plane did not answer, so nothing is known about this attempt. Open this item's page to see its state.";
const LOGIN_NO_ANSWER_LINE = 'The Control Plane did not answer, so nothing is known about this attempt. Reload the page to see whether you are unlocked.';
const HTTP_SERVER_ERROR_FIRST = 500;

/** A write that got no answer, or a crash no gate named, may have landed: only a refusal that names its reason proves nothing was written. */
export function leavesOutcomeUnknown(problem: ApiProblem): boolean {
  return problem.kind === 'server-down' || (problem.kind === 'refused' && problem.reason === undefined && problem.status >= HTTP_SERVER_ERROR_FIRST);
}

/** harness owner's own refusal: it read memory and found the reply no longer fits, or could not run. */
export function isCliRefusal(problem: ApiProblem): boolean {
  return problem.kind === 'refused' && problem.reason === 'cli';
}

function gateSentences(ownerOrigin: string): Readonly<Record<GateReason, string>> {
  const wrongPlace = `Owner actions work only on ${ownerOrigin}. Open the page there.`;
  return {
    host: wrongPlace,
    origin: wrongPlace,
    'fetch site': wrongPlace,
    'rate limit': 'Too many owner requests in a minute. Wait a minute and try again.',
    'content type': RELOAD_LINE,
    'length required': RELOAD_LINE,
    'too large': 'That is more than the Control Plane takes at once. Shorten your words and try again.',
    session: 'Your owner login has ended. Unlock again to go on.',
    form: 'The Control Plane could not read this form. Reload the page and try again.',
    csrf: 'You unlocked again after this page was opened, so this was refused. Try again; you do not need to reload.',
    confirm: 'This confirmation does not match the preview, or is older than 10 minutes. Preview again.',
    'confirm spent': "This confirmation was already used. Open this item's page to see its state.",
    malformed: `That is not an unlock code. A code has 16 letters and digits in four groups, like ${CODE_EXAMPLE}.`,
    forged: SPENT_CODE_LINE,
    expired: SPENT_CODE_LINE,
    used: SPENT_CODE_LINE,
    'login active': 'A login is already active. Lock it first, or wait until it ends.',
  };
}

function cliSentence(reason: string): string {
  const sentence = reason === '' || /[.!?]$/.test(reason) ? reason : `${reason}.`;
  return SAYS_WHAT_BECAME.some((mark) => reason.includes(mark)) ? sentence : `${sentence} ${NOTHING_WRITTEN_LINE}`.trim();
}

// Owner actions are POSTs and are never retried: with no answer nothing is known, so the sentence says where to look.
export function refusalSentence(problem: ApiProblem, ownerOrigin: string): string {
  if (problem.kind === 'server-down') return NO_ANSWER_LINE;
  if (problem.kind !== 'refused' || problem.reason === undefined) return problemSentence(problem);
  if (problem.reason === 'cli') return problem.refusal === 'stale' ? REPLY_CHANGED_LINE : cliSentence(problem.detail ?? '');
  if (CHAT_REASON_SET.has(problem.reason)) return problem.detail ?? problemSentence(problem);
  const sentences: Readonly<Record<string, string>> = gateSentences(ownerOrigin);
  const known = Object.hasOwn(sentences, problem.reason) ? sentences[problem.reason] : undefined;
  return known ?? problemSentence(problem);
}

/** What a failed write says: the server's own sentence when the outcome is unknown, never a refusal that invites a resend. */
export function failedWriteSentence(problem: ApiProblem, ownerOrigin: string): string {
  if (!leavesOutcomeUnknown(problem)) return refusalSentence(problem, ownerOrigin);
  return (problem.kind === 'refused' ? problem.detail : undefined) ?? NO_ANSWER_LINE;
}

/** An unlock or a lock has no item to look at: with no answer, the login's own state is what to read. */
export function loginRefusalSentence(problem: ApiProblem, ownerOrigin: string): string {
  return problem.kind === 'server-down' ? LOGIN_NO_ANSWER_LINE : refusalSentence(problem, ownerOrigin);
}

/** The read-only line the old server pages wrote, word for word. */
export function readOnlyLine(envFile: string | null): string {
  return `Read-only. Answering here is off: it needs the owner-writes package and HELM_CONTROL_PLANE_ENCRYPTION_KEY in ${envFile ?? '.env'}.`;
}

export interface ReplyWords {
  readonly heading: string;
  readonly approveBox: string;
  readonly ownLabel: string;
  readonly hint: string;
}

const CONFIRM_NEXT = 'You confirm on the next step; nothing is written before that.';
export const ANSWER_WORDS: ReplyWords = {
  heading: 'Your answer', approveBox: 'The team recommends', ownLabel: 'Or write your own',
  hint: `Answer closes the question with your words as your decision. A note goes to the team and the question stays open. ${CONFIRM_NEXT}`,
};
export const VERDICT_WORDS: ReplyWords = {
  heading: 'Your verdict', approveBox: 'This decision waits for your approval', ownLabel: 'Not right? Say what holds instead, or the narrower rule',
  hint: 'Reject: your words become the decision, and this one is revoked. Ask to clarify: your words become a new, narrower decision that '
    + `replaces this one; it is not a question to the team. ${CONFIRM_NEXT}`,
};
export const CHOICE_LABELS: Readonly<Record<ReplyChoice, string>> = {
  approve: 'Approve', ok: 'Confirm', answer: 'Answer and close', partial: 'Send as note, keep open', no: 'Reject with these words', clarify: 'Ask to clarify',
};
export const CLOSED_LINES: Readonly<Record<ClosedReason, string>> = {
  'no-bound-text': "No bound text to approve: answer this one in Helm's chat.",
  'not-open': "Not open yet. A verdict becomes possible when Helm's next daily digest lists this decision.",
};
export const NO_RECOMMENDATION_LINE = 'The team gave no recommendation, so there is nothing to approve.';

export function bindingLine(target: ReplyTargetReply): string {
  const digest = target.digest_day === null ? '' : ` Digest ${target.digest_day}.`;
  return `Your answer binds to the "${target.bound_section}" text of ${target.bound_id}, version ${target.rec_tag}. `
    + `If that text changes before you confirm, the write is refused and you see the new text.${digest}`;
}

export function statusWords(status: string): string {
  return status.replaceAll('_', ' ');
}

export interface MoveLine {
  readonly text: string;
  readonly alert: boolean;
}

const MOVE_UNKNOWN_LINE = 'The Control Plane did not finish, so this move may have landed. Reload the page to see its status now.';
// What the CLI answers when the file it writes changed between its read and its write.
const BUSY_LINE = `Memory was being written at the same moment. ${NOTHING_WRITTEN_LINE} Try again.`;

export type WriteOutcome = 'written' | 'unknown' | 'stale' | 'busy' | 'refused';

/** What became of a write with no preview: the first rule that matches decides, and the CLI's reason is read only for "may be written". */
export function writeOutcome(reply: ReplyResult<CliResult>): WriteOutcome {
  if (reply.ok) return reply.value.status === 'written' ? 'written' : 'unknown';
  const { problem } = reply;
  if (leavesOutcomeUnknown(problem) || (problem.kind === 'refused' && problem.detail?.includes(MAY_BE_WRITTEN_MARK))) return 'unknown';
  return problem.kind === 'refused' && (problem.refusal === 'stale' || problem.refusal === 'busy') ? problem.refusal : 'refused';
}

export function moveLine(move: StatusMove, outcome: ReplyResult<CliResult>, ownerOrigin: string): MoveLine {
  const became = writeOutcome(outcome);
  if (became === 'written') {
    return { text: `${move.feature_id} moved from ${statusWords(move.from_status)} to ${statusWords(move.to)}.`, alert: false };
  }
  if (outcome.ok || leavesOutcomeUnknown(outcome.problem)) return { text: MOVE_UNKNOWN_LINE, alert: true };
  const problem = outcome.problem;
  if (problem.kind === 'refused') {
    if (became === 'stale') {
      const now = statusWords(problem.currentStatus ?? '');
      return { text: `${move.feature_id} is now ${now}: someone moved it after this page loaded. ${NOTHING_WRITTEN_LINE}`, alert: true };
    }
    if (became === 'busy') return { text: BUSY_LINE, alert: true };
  }
  return { text: refusalSentence(problem, ownerOrigin), alert: true };
}

export const TOO_LONG_LINE = 'This text is too long to send. Shorten it; nothing is cut for you.';

/** The one line a comment leaves, whatever became of it. */
export function commentLine(reply: ReplyResult<CliResult>, ownerOrigin: string): string {
  const outcome = writeOutcome(reply);
  if (outcome === 'written') return 'Your comment is written.';
  if (reply.ok || outcome === 'unknown') return 'This comment may have been written: look for it above. Sending it again unchanged does not write it twice.';
  return outcome === 'busy' ? BUSY_LINE : refusalSentence(reply.problem, ownerOrigin);
}

const CLICK_WRITTEN_WORDS = { approve: 'is approved.', reject: 'left the checklist.', add: 'is on the checklist.' } as const;

/** The one line a checklist click leaves, whatever became of it. */
export function checklistLine(click: ChecklistClick, reply: ReplyResult<CliResult>, ownerOrigin: string): string {
  const outcome = writeOutcome(reply);
  const item = click.kind === 'add' ? 'The new item' : click.item_id;
  if (outcome === 'written') return `${item} ${CLICK_WRITTEN_WORDS[click.kind]}`;
  if (reply.ok || outcome === 'unknown') return 'This change may have been written: look at the list above. Pressing the same button again does not write it twice.';
  if (outcome === 'stale') return `${item} is no longer as this page showed it. ${NOTHING_WRITTEN_LINE}`;
  return outcome === 'busy' ? BUSY_LINE : refusalSentence(reply.problem, ownerOrigin);
}

const RECORDED_LINES: Readonly<Record<ReplyChoice, string>> = {
  approve: 'Your answer is recorded, and the question is closed.',
  answer: 'Your answer is recorded, and the question is closed.',
  partial: 'Your note is recorded, and the question stays open.',
  ok: 'Your verdict is recorded: the decision is now in force.',
  no: 'Your verdict is recorded: your words are the new decision, and the old one is revoked.',
  clarify: 'Your verdict is recorded: your words are the new, narrower decision, and it replaces the old one.',
};
const DECISION_ONLY_LINE = 'Your answer is saved as a decision, but the question is still open, because the last step failed. '
  + "Send the same answer again on the question's own page to finish; another answer is refused.";
const CLOSING_UNKNOWN_LINE = 'Your answer is saved as a decision, but it is not known whether the question was closed. '
  + "If it is still open, send the same answer again on the question's own page to finish; another answer is refused.";
const CLAIM_ONLY_LINE = 'Your reply is not recorded. The write stopped after its first step, which only marked the question as taken. Preview it again to send it.';
const NO_RESULT_LINE = 'It is not known whether this was recorded. This page now shows what memory holds. '
  + 'If your reply is not there, open this item again and send the same one.';
// The CLI's steps that write a decision: an answer's own, and a verdict, whose record is the decision that now holds.
const DECIDING_STEPS: ReadonlySet<string> = new Set(['decide', 'verdict']);

/** What the page says of a confirmed reply, whatever became of it. */
export interface ReplyOutcome {
  readonly heading: 'Recorded' | 'Not finished' | 'Outcome unknown' | 'Not written';
  readonly sentence: string;
  /** The decision the reply made or settled, to link. */
  readonly decision?: string;
  /** Whether the form offers to send it again: nothing the owner said was kept, or the same answer finishes with the decision already saved. */
  readonly again: boolean;
}

/** The steps the CLI wrote tell a stopped write's three cases apart: its decision, only the claim, or nothing known;
 * they say nothing of a step whose commit may have landed. */
export function replyOutcome(choice: ReplyChoice, reply: ReplyResult<CliResult>, ownerOrigin: string): ReplyOutcome {
  if (!reply.ok) {
    const unknown = writeOutcome(reply) === 'unknown';
    return { heading: unknown ? 'Outcome unknown' : 'Not written', sentence: failedWriteSentence(reply.problem, ownerOrigin), again: !unknown };
  }
  const { status, records, reason } = reply.value;
  const decision = records.find((record) => DECIDING_STEPS.has(record.step))?.id;
  if (status === 'written') return { heading: 'Recorded', sentence: RECORDED_LINES[choice], decision, again: false };
  if (records.length === 0 || reason.includes(MAY_BE_WRITTEN_MARK)) {
    return { heading: 'Outcome unknown', sentence: decision ? CLOSING_UNKNOWN_LINE : NO_RESULT_LINE, decision, again: decision !== undefined };
  }
  return { heading: 'Not finished', sentence: decision ? DECISION_ONLY_LINE : CLAIM_ONLY_LINE, decision, again: true };
}
