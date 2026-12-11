// What a record's meta row shows besides its id: its labels and severity, its state pill and its created day, read from its fields as written; also the retired mark line and a task's Retired acceptance section.
import type { RecordReply, RecordSummary } from '../api/resources';
import { SEVERITY_HUES, type LabelHue } from '../components/looks';
import { isBlocking, RETIRED_STATE } from '../lists/recordGroups';
import { acceptanceOf, BULLET, retiredItemMark, textOf, type TextSection } from './recordFacts';

export interface RecordLabel {
  readonly text: string;
  readonly hue: LabelHue;
}

const BLOCKS_LABEL: RecordLabel = { text: 'blocks', hue: 'red' };
const TAG_SEPARATOR = ',';
const BLOCKING_KIND = 'question';
// The kind whose labels and severity are read.
const LABELLED_KIND = 'task';
const PLAIN_HUE: LabelHue = 'plain';
// The ISO forms Python's fromisoformat reads: a date, then a time with or without colons, then Z or an offset.
const ISO_MOMENT = new RegExp('^(?<year>\\d{4})-(?<month>\\d{2})-(?<day>\\d{2})'
  + '(?:[T ](?<hour>\\d{2})(?::?(?<minute>\\d{2})(?::?(?<second>\\d{2})(?:[.,]\\d+)?)?)?)?'
  + '(?<zone>Z|(?<sign>[+-])(?<offsetHours>\\d{2})(?::?(?<offsetMinutes>\\d{2}))?)?$');
const HOURS_PER_DAY = 24;
const MINUTES_PER_HOUR = 60;
const MILLISECONDS_PER_MINUTE = 60_000;
const ISO_DAY_LENGTH = 10;
const RETIRED_ACCEPTANCE = 'Retired acceptance';
const MARK_SEPARATOR = ' · ';
const LINE_SEPARATOR = ' ';

function tagsOf(value: unknown): readonly string[] {
  const written = Array.isArray(value) ? value.map(textOf) : textOf(value).split(TAG_SEPARATOR);
  return written.map((tag) => tag.trim()).filter((tag) => tag !== '');
}

/** A record's labels as written: a task's feature labels, any other record's tags. */
export function labelWordsOf(summary: RecordSummary): readonly string[] {
  return tagsOf(summary.kind === LABELLED_KIND ? summary.fields.labels : summary.fields.tags);
}

export function labelsOf(summary: RecordSummary): readonly RecordLabel[] {
  const blocks = summary.kind === BLOCKING_KIND && isBlocking(summary) ? [BLOCKS_LABEL] : [];
  const severity = summary.kind === LABELLED_KIND ? textOf(summary.fields.severity) : '';
  const severities = severity === '' ? [] : [{ text: severity, hue: Object.hasOwn(SEVERITY_HUES, severity) ? SEVERITY_HUES[severity as keyof typeof SEVERITY_HUES] : PLAIN_HUE }];
  return [...blocks, ...severities, ...labelWordsOf(summary).map((text): RecordLabel => ({ text, hue: PLAIN_HUE }))];
}

export function stateOf(summary: RecordSummary): string {
  return summary.status ?? textOf(summary.fields.result);
}

type MomentFields = readonly [year: number, monthIndex: number, day: number, hour: number, minute: number, second: number];

function fieldsOf(moment: Date): MomentFields {
  return [moment.getUTCFullYear(), moment.getUTCMonth(), moment.getUTCDate(), moment.getUTCHours(), moment.getUTCMinutes(), moment.getUTCSeconds()];
}

// Main's created_date: a zoned date-time's UTC day, else the date written, else nothing when the whole text is no ISO moment.
export function createdDay(createdAt: string | null): string {
  const parts = createdAt === null ? undefined : ISO_MOMENT.exec(createdAt)?.groups;
  if (parts === undefined) return '';
  const asked: MomentFields = [Number(parts.year), Number(parts.month) - 1, Number(parts.day),
    Number(parts.hour ?? 0), Number(parts.minute ?? 0), Number(parts.second ?? 0)];
  const [offsetHours, offsetMinutesPast] = [Number(parts.offsetHours ?? 0), Number(parts.offsetMinutes ?? 0)];
  const written = new Date(Date.UTC(...asked));
  // Date.UTC rolls an impossible field over (a 13th month, a 25th hour), so a moment that does not read back is none at all.
  const readBack = fieldsOf(written);
  const isMoment = asked.every((value, index) => value === readBack[index]) && offsetHours < HOURS_PER_DAY && offsetMinutesPast < MINUTES_PER_HOUR;
  if (!isMoment) return '';
  const writtenDay = written.toISOString().slice(0, ISO_DAY_LENGTH);
  // A bare date keeps its day whatever zone follows it, as main's does.
  if (parts.hour === undefined || parts.zone === undefined) return writtenDay;
  const offsetSign = parts.sign === '-' ? -1 : 1;
  const offsetMinutes = offsetHours * MINUTES_PER_HOUR + offsetMinutesPast;
  return new Date(written.getTime() - offsetSign * offsetMinutes * MILLISECONDS_PER_MINUTE).toISOString().slice(0, ISO_DAY_LENGTH);
}

/** How a mark reads, for a record or an acceptance item alike: each part only when the mark holds it. */
export function retiredLine(mark: Readonly<Record<string, unknown>>): string {
  const reason = textOf(mark.retired_reason);
  const day = createdDay(textOf(mark.retired_at) || null);
  const writer = textOf(mark.retired_by);
  const decision = textOf(mark.retired_decision);
  const parts = [RETIRED_STATE, reason && `as ${reason}`, day && `on ${day}`, writer && `by ${writer}`, decision && `under ${decision}`];
  return parts.filter((part) => part !== '').join(LINE_SEPARATOR);
}

/** One section of a task's retired acceptance items, each with its mark line; none when it retired none. */
export function retiredAcceptanceOf(reply: RecordReply): readonly TextSection[] {
  const lines = acceptanceOf(reply).flatMap((item) => {
    const mark = retiredItemMark(reply, item);
    return mark === null ? [] : [`${BULLET}${item}${MARK_SEPARATOR}${retiredLine(mark)}`];
  });
  return lines.length === 0 ? [] : [{ name: RETIRED_ACCEPTANCE, text: lines.join('\n') }];
}
