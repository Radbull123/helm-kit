// The words the digest's report builds from a day's view.
import type { DigestDayView } from '../api/resources';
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
