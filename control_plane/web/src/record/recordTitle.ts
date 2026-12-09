// The title a record or a related row shows: its own title, else its statement on one line, else its id, chosen on the screen from the record's own fields.
import type { RecordSummary } from '../api/resources';
import { textOf } from './recordFacts';

const SPACE = ' ';
const WHITESPACE_RUN = /\s+/u;

/** The statement as `harness decide` writes it into a heading: each run of whitespace one space. */
export function oneLine(text: string | null): string | null {
  return text === null ? null : text.split(WHITESPACE_RUN).filter(Boolean).join(SPACE);
}

export function shownTitle(summary: RecordSummary): string {
  if (summary.kind === 'evidence') return textOf(summary.fields.criterion) || summary.id;
  if (summary.kind === 'action') return `${textOf(summary.fields.kind)}: ${textOf(summary.fields.target)}`;
  return summary.title ?? oneLine(summary.statement) ?? summary.id;
}

/** Rows and the newest-decision cards cut a title here, as the old rows did; the API sends it whole. */
export const LIST_TITLE_MAX = 220;

export function listedTitle(summary: RecordSummary): string {
  return Array.from(shownTitle(summary)).slice(0, LIST_TITLE_MAX).join('');
}
