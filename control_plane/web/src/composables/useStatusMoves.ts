// The owner's status moves: each a Vue Query mutation under one key, so every part sees the moves running anywhere, and the tasks
// are read again whenever one settles, whatever its outcome.
import { useMutation, useMutationState, useQueryClient } from '@tanstack/vue-query';
import { ref, type Ref } from 'vue';
import { change, type StatusMove } from '../api/owner';
import { collectionKey, recordKey, WAITING_KEY } from '../api/resources';
import { moveLine, type MoveLine } from '../owner/ownerSentences';
import { useOwnerSession } from './useOwnerSession';

export const OWNER_CHANGE_KEY = ['owner-change'] as const;

/** A move's outcome line, with the task and module the move was for, so a part shows only the outcome of its own task or module. */
export interface MoveNote extends MoveLine {
  readonly featureId: string;
  readonly module: string;
}

export interface StatusMoves {
  readonly running: Readonly<Ref<readonly StatusMove[]>>;
  readonly line: Readonly<Ref<MoveNote | undefined>>;
  readonly move: (move: StatusMove) => void;
}

export function useStatusMoves(): StatusMoves {
  const queryClient = useQueryClient();
  const { session, ownerOrigin, noteRefusal } = useOwnerSession();
  const line = ref<MoveNote>();
  const mutation = useMutation({
    mutationKey: OWNER_CHANGE_KEY,
    mutationFn: (move: StatusMove) => change(move, session.value?.csrf ?? ''),
    onSuccess: (outcome, move) => {
      line.value = { featureId: move.feature_id, module: move.module, ...moveLine(move, outcome, ownerOrigin) };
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
  const clearLine = (): void => {
    line.value = undefined;
  };
  return {
    running,
    line,
    move: (statusMove) => {
      if (!session.value?.csrf) return;
      clearLine();  // a repeated outcome must change the text, or a screen reader does not announce it again
      mutation.mutate(statusMove);
    },
  };
}
