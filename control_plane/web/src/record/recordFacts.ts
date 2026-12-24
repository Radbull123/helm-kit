// What a record's rail, sections and answer line say, chosen on the screen the way main's pages chose them on the server.
import type { AnswerReply, RecordKind, RecordReply, RecordSummary } from '../api/resources';

export interface FactRow {
  readonly name: string;
  readonly text: string;
}

export interface TextSection {
  readonly name: string;
  readonly text: string;
}

type FactSource = (reply: RecordReply) => unknown;
type FactList = readonly (readonly [string, FactSource])[];

export const KIND_LABELS = {
  task: 'Task', question: 'Question', decision: 'Decision', escalation: 'Escalation', evidence: 'Evidence', action: 'Action',
} as const satisfies Record<RecordKind, string>;
// The folder a question sits in, in the words main's pages used.
const PLACE_LABELS: Readonly<Record<string, string>> = { inbox: 'open', processing: 'claimed by Helm', archive: 'closed' };
const BOTTOM_LINE_FIELD = 'bottom_line';
export const SUMMARY_LABEL = 'Summary';
// What the generic rail leaves out: ids, provenance, the time "Recorded" shows, the status the record's pill already shows as the server decides it,
// and the bottom line the Summary block shows.
const HIDDEN_FIELDS: ReadonlySet<string> = new Set(['id', 'legacy_ids', 'provenance', 'recorded_at', 'source', 'recorded_by', 'status',
  BOTTOM_LINE_FIELD]);
const PRIORITY_FIELD = 'priority';
const LIST_SEPARATOR = ', ';
const ANSWER_SEPARATOR = ' · ';
const UNKNOWN_END = '?';
const DONE_WHEN = 'Done when';
const BULLET = '• ';
const UNNAMED_SECTION = 'Text';
const NONE_TEXT = 'none';
const OWNER_ANSWER_SECTION = "Owner's answer";  // where the CLI writes the decision that closes an escalation

/** A field's value as text: a list joined, a number or boolean as written, nothing for null, '', [] or {}. */
export function textOf(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.map(textOf).join(LIST_SEPARATOR);
  return Object.keys(value).length === 0 ? '' : JSON.stringify(value);
}

const field = (name: string): FactSource => (reply) => reply.fields[name];
const recorded: FactSource = (reply) => reply.recorded_at;
const created: FactSource = (reply) => reply.created_at;
const fromTo: FactSource = (reply) => `${textOf(reply.fields.from) || UNKNOWN_END} → ${textOf(reply.fields.to) || UNKNOWN_END}`;
const place: FactSource = (reply) => PLACE_LABELS[textOf(reply.fields.place)];

// The fact lists main's record page showed, Priority left out: it rides in the badge, as that page drew it.
const FACTS_BY_KIND: Readonly<Partial<Record<RecordKind, FactList>>> = {
  task: [['Iteration', field('iteration')], ['Iteration goal', field('iteration_goal')], ['Depends on', field('depends_on')],
    ['Review passed', field('passes_review')], ['Old ids', field('legacy_ids')]],
  question: [['Where', place], ['Blocks work', field('blocking')], ['Category', field('category')], ['From → to', fromTo],
    ['Task', field('feature')], ['Tags', field('tags')], ['Asked', created]],
  decision: [['Decided by', field('decided_by')], ['Category', field('category')], ['Question', field('question')],
    ['Precedents', field('precedents')], ['Replaces', field('supersedes')], ['Replaced by', field('superseded_by')],
    ['Recorded', recorded]],
};

function genericFacts(reply: RecordReply): FactList {
  const shown = Object.keys(reply.fields).filter((name) => !HIDDEN_FIELDS.has(name));
  return [...shown.map((name) => [name, field(name)] as const), ['Recorded', recorded] as const];
}

export function factsOf(reply: RecordReply): readonly FactRow[] {
  return (FACTS_BY_KIND[reply.kind] ?? genericFacts(reply))
    .map(([name, source]) => ({ name, text: textOf(source(reply)) }))
    .filter((row) => row.text !== '');
}

export function priorityOf(summary: RecordSummary): string | null {
  return textOf(summary.fields[PRIORITY_FIELD]) || null;
}

/** The record's own verdict, for the Summary block; '' when it writes none or only blank space. */
export function bottomLineOf(summary: RecordSummary): string {
  return textOf(summary.fields[BOTTOM_LINE_FIELD]).trim();
}

export function kindLabel(kind: RecordKind): string {
  return KIND_LABELS[kind];
}

export function textSectionsOf(reply: RecordReply): readonly TextSection[] {
  const acceptance = reply.kind === 'task' ? reply.fields.acceptance : undefined;
  // The checklist's rows stand in for "Done when" only when they show every item; a row with no state only waits to be one.
  const doneWhen = Array.isArray(acceptance) && acceptance.length > 0 && reply.checklist?.filter((row) => row.state !== null).length !== acceptance.length
    ? [{ name: DONE_WHEN, text: acceptance.map((item) => `${BULLET}${textOf(item)}`).join('\n') }]
    : [];
  const own = reply.sections
    .filter((section) => section.text.trim().toLowerCase() !== NONE_TEXT)
    .map((section) => ({ name: section.name ?? UNNAMED_SECTION, text: section.text }));
  return [...doneWhen, ...own];
}

/** The answer a record already has: a question's own, or the one that closed an escalation. */
export function givenAnswerOf(reply: RecordReply): { readonly line: string; readonly text: string } | null {
  if (reply.answer) return { line: answerLine(reply.answer), text: reply.answer.text };
  const closed = reply.kind === 'escalation' && reply.status === 'closed';
  const text = closed ? reply.sections.find((section) => section.name === OWNER_ANSWER_SECTION)?.text : undefined;
  return text === undefined ? null : { line: textOf(reply.fields.decision), text };
}

export function answerLine(answer: AnswerReply): string {
  const parts = [answer.decision, answer.replaced ? `replaces ${answer.replaced}` : null, answer.answered_by, answer.answered_at];
  return parts.filter((part): part is string => Boolean(part)).join(ANSWER_SEPARATOR);
}
