// What the owner decides on a record: the text an answer binds to, split into the points it lists and the rest, and the options the
// record was asked with.
import type { RecordKind, RecordReply } from '../api/resources';
import { textSectionsOf } from './recordFacts';

/** A text with the record it comes from, whose mentions link its ids. */
export interface SourcedText {
  readonly text: string;
  readonly source: RecordReply;
}
export interface PickedPoint {
  readonly decided: string;
  readonly pick: string;
}

// The section each kind's writer puts its pick in, as the server's OWN_SECTION_OF_KIND names it, and the one it puts options in.
const PICK_SECTION_OF_KIND: Readonly<Partial<Record<RecordKind, string>>> = {
  question: 'What the team would do', escalation: 'Recommendation', decision: 'Decision',
};
const OPTIONS_SECTION_OF_KIND: Readonly<Partial<Record<RecordKind, string>>> = { question: 'Options the team sees', escalation: 'Options' };
// `- <what is decided> => <the team's pick>`, one line, split at the first arrow: the form a recommendation lists its points in. A line that
// opens an HTML comment is no point: the rec-tag leaves the comment out.
const POINT_LINE = /^- (?!.*<!--)(\S.*?) => (\S.*)$/u;
// The server's `recommends` rule: nothing, or a bare `none`, full stops aside.
const NO_PICK = /^[\s.]*(?:none)?[\s.]*$/iu;

/** The named section of a record, with the record itself; null when there is no record or it writes no such section. */
export function sectionIn(source: RecordReply | null | undefined, name: string | undefined): SourcedText | null {
  if (!source) return null;
  const section = textSectionsOf(source).find((shown) => shown.name === name);
  return section === undefined ? null : { text: section.text, source };
}

/** The record's own pick, '' when its writer gave none; null for a record that asks nothing: a decision asks only while it is pending review. */
export function pickOf(record: RecordReply): SourcedText | null {
  const name = PICK_SECTION_OF_KIND[record.kind];
  if (name === undefined || (record.kind === 'decision' && record.status !== 'pending-review')) return null;
  return sectionIn(record, name) ?? { text: '', source: record };
}

/** The options a record was asked with, as written. */
export function optionsIn(source: RecordReply): SourcedText | null {
  return sectionIn(source, OPTIONS_SECTION_OF_KIND[source.kind]);
}

/** The open escalation a question stands under, whose text and options are then the ones an answer binds to. */
export function escalatedAs(record: RecordReply): string | null {
  if (record.kind !== 'question') return null;
  return record.related.find((item) => item.relation === 'escalations' && item.status === 'open')?.id ?? null;
}

/** The options one by one, without the list mark `harness` writes before each; the words stay as written. A text that holds a comment is
 * one row, as written: splitting it could tear the comment from its marks. */
export function optionRows(text: string): readonly string[] {
  if (text.includes('<!--')) return [text];
  return text.split(/^- /mu).map((option) => option.trimEnd()).filter(Boolean);
}

/** The points are the unbroken run of point lines the text starts with; from the first other line on it is text as written, so a condition
 * or a comment between points is never lost. Null when the team gave no pick. */
export function splitPick(text: string): { readonly points: readonly PickedPoint[]; readonly rest: string } | null {
  if (NO_PICK.test(text)) return null;
  const lines = text.split('\n');
  const points: PickedPoint[] = [];
  for (const line of lines) {
    const [, decided, pick] = POINT_LINE.exec(line) ?? [];
    if (decided === undefined || pick === undefined) break;
    points.push({ decided, pick });
  }
  return { points, rest: lines.slice(points.length).join('\n').replace(/^\n+/u, '') };
}
