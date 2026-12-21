// Where a board card shows while the owner's moves run, and whether a card may start one; pure, so the board only draws it.
import type { StatusMove } from '../api/owner';

export function placedTasks<Task extends { readonly id: string; readonly status: string | null }>(
  tasks: readonly Task[], running: readonly StatusMove[]): readonly Task[] {
  return tasks.map((task) => {
    const move = running.find((candidate) => candidate.feature_id === task.id);
    return move === undefined ? task : { ...task, status: move.to };
  });
}

export function mayMove(id: string, running: readonly StatusMove[]): boolean {
  return !running.some((move) => move.feature_id === id);
}
