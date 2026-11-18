// What the owner flow says: the unlock screen, the owner's access line and the answer block.
export const CODE_EXAMPLE = '7R2K-9DPA-M4QX-H1TB';
const SPENT_CODE = 'This code was used or has expired: run harness web unlock again.';

/** The server's refusal of a typed code, by its error, and what the owner does next. */
export const UNLOCK_REFUSALS: Readonly<Record<string, string>> = {
  'refused: used': SPENT_CODE,
  'refused: expired': SPENT_CODE,
  'refused: forged': SPENT_CODE,
  'refused: login active': 'A login is already active. Lock it first, or wait until it ends.',
  'refused: malformed': `That is not an unlock code. A code has 16 letters and digits in four groups, like ${CODE_EXAMPLE}.`,
};

export function readOnlyLine(envFile: string): string {
  return `Read-only. Answering here is off: it needs HELM_CONTROL_PLANE_ENCRYPTION_KEY in ${envFile}.`;
}
