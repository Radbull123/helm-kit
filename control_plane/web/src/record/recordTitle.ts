// The title a record or a related row shows: main's built title, now chosen on the screen from the record's own fields.
import type { RecordSummary } from '../api/resources';
import { textOf } from './recordFacts';

export function shownTitle(summary: RecordSummary): string {
  if (summary.kind === 'evidence') return textOf(summary.fields.criterion) || summary.id;
  if (summary.kind === 'action') return `${textOf(summary.fields.kind)}: ${textOf(summary.fields.target)}`;
  return summary.title ?? summary.id;
}
