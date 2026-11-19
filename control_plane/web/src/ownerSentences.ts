// What the owner flow says: the unlock screen, the owner's access line and the answer block.
export const CODE_EXAMPLE = '7R2K-9DPA-M4QX-H1TB';
const SPENT_CODE = 'This code was used or has expired: run harness web unlock again.';

/** The server's refusal of a typed code, by its error, and what the owner does next. */
export const UNLOCK_SENTENCES: Readonly<Record<string, string>> = {
  'refused: used': SPENT_CODE,
  'refused: expired': SPENT_CODE,
  'refused: forged': SPENT_CODE,
  'refused: login active': 'A login is already active. Lock it first, or wait until it ends.',
  'refused: malformed': `That is not an unlock code. A code has 16 letters and digits in four groups, like ${CODE_EXAMPLE}.`,
};

export function readOnlyLine(envFile: string): string {
  return `Read-only. Answering here is off: it needs HELM_CONTROL_PLANE_ENCRYPTION_KEY in ${envFile}.`;
}

export const NO_BOUND_TEXT_LINE = "No bound text to approve: answer this one in Helm's chat.";
export const NO_RECOMMENDATION_LINE = 'The team gave no recommendation, so there is nothing to approve.';
export const NOT_OPEN_LINE = "Not open yet. A verdict becomes possible when Helm's next daily digest lists this decision.";
export const ANSWER_HINT = 'Answer closes the question with your words as your decision. A note goes to the team and the question stays open. '
  + 'You confirm next; nothing is written before that.';
export const VERDICT_HINT = 'Reject replaces this decision with your words. Clarify sends it back and keeps it pending. '
  + 'You confirm next; nothing is written before that.';
export const STOPPED_LINE = 'Part of this was written. Open the item in Waiting for you and preview it again; the write finishes the missing steps. Tell Helm.';
export const ABOUT_TO_WRITE = 'You are about to write, as the owner via the Control Plane:';
export const SPENT_CONFIRM_LINE = "This confirmation was already used. Open Waiting for you to see the item's state.";
export const NOTHING_WRITTEN_LINE = 'Nothing was written.';

export function changedLine(seenTag: string, currentTag: string): string {
  return `This item changed after you opened it. You saw ${seenTag}; it is now ${currentTag}.`;
}

export const NOTHING_WAITING_LINE = 'Nothing waits on you here.';
