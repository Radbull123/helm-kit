// Where a board card shows while the owner's moves run, and whether a card may start one; pure, so the board only draws it.
import type { StatusMove } from '../api/owner';
import type { RecordReply } from '../api/resources';

export function placedTasks<Task extends Pick<RecordReply, 'id' | 'status'>>(
  tasks: readonly Task[], running: readonly StatusMove[]): readonly Task[] {
  return tasks.map((task) => {
    const move = running.find((candidate) => candidate.feature_id === task.id);
    return move === undefined ? task : { ...task, status: move.to };
  });
}

export function mayMove(featureId: string, running: readonly StatusMove[]): boolean {
  return !running.some((move) => move.feature_id === featureId);
}
