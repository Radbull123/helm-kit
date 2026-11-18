// What a task's card on the board says beyond its title: the iteration it belongs to and its foot line.
import type { components } from '../api/types.gen';
import { footText } from '../components/footText';
import type { RecordRef } from '../paths';

type Task = components['schemas']['Card'];

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

/** "In it-1" for a task in an iteration; a task with none has no such line. */
export function iterationContext(iteration: unknown): string | undefined {
  return iteration === null || iteration === undefined ? undefined : `In ${String(iteration)}`;
}

export function cardFoot(task: Task): string {
  return footText([task.created ? `Created ${task.created}` : '', task.decisions ? plural(task.decisions, 'decision') : '',
    task.open_questions ? plural(task.open_questions, 'open question') : '']);
}

// A board's cards are tasks by the board's definition, so the board names their kind once.
export function taskRef(id: string): RecordRef {
  return { id, kind: 'task' };
}
