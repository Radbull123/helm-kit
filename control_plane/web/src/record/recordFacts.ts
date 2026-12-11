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
/** The four fields a retired record carries, as the API's services/memory_port.py names them; written again here, as every rule is. */
export const RETIRED_FIELDS = ['retired_reason', 'retired_at', 'retired_by', 'retired_decision'] as const;
const RETIRED_ACCEPTANCE_FIELD = 'retired_acceptance';
const ITEM_ID_SEPARATOR = ': ';
// What the generic rail leaves out: ids, provenance, the time "Recorded" shows, and the retired mark, which has its own line.
const HIDDEN_FIELDS: ReadonlySet<string> = new Set(['id', 'legacy_ids', 'provenance', 'recorded_at', 'source', 'recorded_by', ...RETIRED_FIELDS]);
const PRIORITY_FIELD = 'priority';
const LIST_SEPARATOR = ', ';
const ANSWER_SEPARATOR = ' · ';
const UNKNOWN_END = '?';
const DONE_WHEN = 'Done when';
export const BULLET = '• ';
const UNNAMED_SECTION = 'Text';
const NONE_TEXT = 'none';

/** A field's value as text: a list joined, a number or boolean as written, nothing for null, '', [] or {}. */
export function textOf(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.map(textOf).join(LIST_SEPARATOR);
  return Object.keys(value).length === 0 ? '' : JSON.stringify(value);
}

function isPlainObject(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Whether a record's fields, or a task's entry for one acceptance item, hold a value in any of the four. */
export function carriesMark(fields: Readonly<Record<string, unknown>>): boolean {
  return RETIRED_FIELDS.some((name) => textOf(fields[name]) !== '');
}

/** A task's acceptance items as text; none for any other kind or when the field is no list. */
export function acceptanceOf(reply: RecordReply): readonly string[] {
  const acceptance = reply.kind === 'task' ? reply.fields.acceptance : undefined;
  return Array.isArray(acceptance) ? acceptance.map(textOf) : [];
}

/** The mark a task keeps for one acceptance item, matched by the item's `<id>: ` prefix; null when there is none or it is no object. */
export function retiredItemMark(reply: RecordReply, item: string): Readonly<Record<string, unknown>> | null {
  const marks = reply.fields[RETIRED_ACCEPTANCE_FIELD];
  if (!isPlainObject(marks)) return null;
  const mark = Object.entries(marks).find(([id]) => item.startsWith(`${id}${ITEM_ID_SEPARATOR}`))?.[1];
  return isPlainObject(mark) && carriesMark(mark) ? mark : null;
}

const field = (name: string): FactSource => (reply) => reply.fields[name];
const recorded: FactSource = (reply) => reply.recorded_at;
const fromTo: FactSource = (reply) => `${textOf(reply.fields.from) || UNKNOWN_END} → ${textOf(reply.fields.to) || UNKNOWN_END}`;
const place: FactSource = (reply) => PLACE_LABELS[textOf(reply.fields.place)];

// The fact lists main's record page showed, Priority left out: it rides in the badge, as that page drew it.
const FACTS_BY_KIND: Readonly<Partial<Record<RecordKind, FactList>>> = {
  task: [['Iteration', field('iteration')], ['Iteration goal', field('iteration_goal')], ['Depends on', field('depends_on')],
    ['Review passed', field('passes_review')], ['Old ids', field('legacy_ids')]],
  question: [['Where', place], ['Blocks work', field('blocking')], ['Category', field('category')], ['From → to', fromTo],
    ['Task', field('feature')], ['Tags', field('tags')], ['Asked', recorded]],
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

export function kindLabel(kind: RecordKind): string {
  return KIND_LABELS[kind];
}

export function textSectionsOf(reply: RecordReply): readonly TextSection[] {
  const live = acceptanceOf(reply).filter((item) => retiredItemMark(reply, item) === null);
  const doneWhen = live.length > 0 ? [{ name: DONE_WHEN, text: live.map((item) => `${BULLET}${item}`).join('\n') }] : [];
  const own = reply.sections
    .filter((section) => section.text.trim().toLowerCase() !== NONE_TEXT)
    .map((section) => ({ name: section.name ?? UNNAMED_SECTION, text: section.text }));
  return [...doneWhen, ...own];
}

export function answerLine(answer: AnswerReply): string {
  const parts = [answer.decision, answer.replaced ? `replaces ${answer.replaced}` : null, answer.answered_by, answer.answered_at];
  return parts.filter((part): part is string => Boolean(part)).join(ANSWER_SEPARATOR);
}
