// The owner's status moves: each a Vue Query mutation under one key, so every part sees the moves running anywhere, and the tasks
// are read again whenever one settles, whatever its outcome.
import { useMutation, useMutationState, useQueryClient } from '@tanstack/vue-query';
import { reactive, type Ref } from 'vue';
import { change, type StatusMove } from '../api/owner';
import { collectionKey, recordKey, WAITING_KEY } from '../api/resources';
import { moveLine, type MoveLine } from '../owner/ownerSentences';
import { useOwnerSession } from './useOwnerSession';

export const OWNER_CHANGE_KEY = ['owner-change'] as const;

/** A move's outcome line, with the task and module the move was for, so a part shows only the outcomes of its own task or module. */
export interface MoveNote extends MoveLine {
  readonly featureId: string;
  readonly module: string;
}

export interface StatusMoves {
  readonly running: Readonly<Ref<readonly StatusMove[]>>;
  /** The last outcome of each task moved from this part, by feature id: one task's outcome never replaces another's. */
  readonly lines: ReadonlyMap<string, MoveNote>;
  readonly move: (move: StatusMove) => void;
}

export function useStatusMoves(): StatusMoves {
  const queryClient = useQueryClient();
  const { session, ownerOrigin, noteRefusal } = useOwnerSession();
  const lines = reactive(new Map<string, MoveNote>());
  const mutation = useMutation({
    mutationKey: OWNER_CHANGE_KEY,
    mutationFn: (move: StatusMove) => change(move, session.value?.csrf ?? ''),
    onSuccess: (outcome, move) => {
      lines.set(move.feature_id, { featureId: move.feature_id, module: move.module, ...moveLine(move, outcome, ownerOrigin) });
      if (!outcome.ok) noteRefusal(outcome.problem);
    },
    onSettled: (_outcome, _error, move) => Promise.all([
      queryClient.invalidateQueries({ queryKey: collectionKey('tasks') }),
      queryClient.invalidateQueries({ queryKey: recordKey('tasks', move.feature_id) }),
      queryClient.invalidateQueries({ queryKey: WAITING_KEY }),
    ]),
  });
  // The mutation cache does not type its variables by key, so the one cast is here.
  const running = useMutationState({ filters: { mutationKey: OWNER_CHANGE_KEY, status: 'pending' },
    select: (pending) => pending.state.variables as StatusMove });
  return {
    running,
    lines,
    move: (statusMove) => {
      if (!session.value?.csrf) return;
      lines.delete(statusMove.feature_id);  // a repeated outcome must change the text, or a screen reader does not announce it again
      mutation.mutate(statusMove);
    },
  };
}
