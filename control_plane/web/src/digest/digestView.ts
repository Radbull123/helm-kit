// The words the digest's report builds from a day's view.
import type { DigestDayView, RecordRef } from '../api/resources';
import { statusWords } from '../owner/ownerSentences';

export type DigestMove = DigestDayView['moves']['done'][number];

/** One row of a lane: a task, or a range of tasks, which has a line and no task of its own. */
export interface LaneRow {
  readonly line: string;
  readonly task: DigestMove | null;
}

const PART_SEPARATOR = ' · ';

function moveWords(move: DigestMove): string {
  return `${statusWords(move.from_status)} → ${statusWords(move.to_status)}`;
}

export function movedRow(task: DigestMove): LaneRow {
  return { line: `${task.id}${PART_SEPARATOR}${moveWords(task)}`, task };
}

function idAfter(id: string): string {
  return id.replace(/\d+$/, (digits) => String(Number(digits) + 1).padStart(digits.length, '0'));
}

/** Neighbours with consecutive ids and the same move become one row; the view already orders a lane by id. */
export function foldedRows(moves: readonly DigestMove[]): readonly LaneRow[] {
  const runs: { readonly first: DigestMove; last: DigestMove; count: number }[] = [];
  for (const move of moves) {
    const run = runs.at(-1);
    if (run !== undefined && move.id === idAfter(run.last.id) && moveWords(move) === moveWords(run.last)) {
      run.last = move;
      run.count += 1;
    } else runs.push({ first: move, last: move, count: 1 });
  }
  return runs.map(({ first, last, count }) => (count === 1 ? movedRow(first)
    : { line: `${first.id}..${last.id} ${moveWords(first)}${PART_SEPARATOR}${count} tasks`, task: null }));
}

/** A row of Done today: a task there that is not done had a PR merged and goes on. */
export function doneRow(task: DigestMove): LaneRow {
  return task.to_status === 'done' ? movedRow(task) : { line: `${task.id}${PART_SEPARATOR}stays in progress`, task };
}

/** The heading of the moved tasks; it names the first day covered when that is not the digest's own. */
export function movedHeading(day: string, since: string): string {
  if (since === day) return 'Tasks moved';
  const part = (shown: Intl.DateTimeFormatOptions): string => new Date(since).toLocaleDateString('en-US', { ...shown, timeZone: 'UTC' });
  return `Tasks moved since ${part({ weekday: 'short' })} ${part({ day: 'numeric' })} ${part({ month: 'short' })}`;
}

export function nextStep({ feature, title }: DigestDayView['next'][number]): string {
  if (feature === null) return 'no next step recorded';
  return title === null ? feature : `${title}${PART_SEPARATOR}${feature}`;
}

const CHANNEL_WORDS: ReadonlyMap<string, string> = new Map([
  ['helm-chat', 'Helm chat'],
  ['relayed', 'relayed from another chat'],
  ['control-pane', 'Control Plane'],
  ['other (flagged)', 'from elsewhere (flagged)'],
  ['control-pane (flagged: no Channel trailer)', 'unconfirmed Control Plane (flagged)'],
]);

export function writesLine(channels: DigestDayView['write_check']['channels']): string {
  const counted = channels.map(({ channel, count }) => `${count} ${CHANNEL_WORDS.get(channel) ?? channel}`);
  return `Your writes in this digest: ${counted.join(', ') || 'none'}.`;
}

/** The record a flagged id names by its form; anything else, such as a commit hash, names none. */
export function flaggedTarget(id: string): RecordRef | null {
  if (id.startsWith('D-')) return { kind: 'decision', id };
  if (id.startsWith('Q-')) return { kind: 'question', id };
  if (id.startsWith('E-')) return { kind: 'escalation', id };
  return /^[A-Z]+-\d+$/.test(id) ? { kind: 'task', id } : null;
}
