// The owner's status moves: each a Vue Query mutation under one key, so every part sees the moves running anywhere, and the tasks
// are read again whenever one settles, whatever its outcome.
import { useMutation, useMutationState, useQueryClient } from '@tanstack/vue-query';
import { computed, ref, type ComputedRef, type Ref } from 'vue';
import { change, type StatusMove } from '../api/owner';
import { moveLine, type MoveLine } from '../owner/ownerSentences';
import { useOwnerSession } from './useOwnerSession';

export const OWNER_CHANGE_KEY = ['owner-change'] as const;
const TASK_LISTS_KEY = ['collection', 'tasks'] as const;

export interface StatusMoves {
  readonly running: ComputedRef<readonly StatusMove[]>;
  readonly line: Ref<MoveLine | undefined>;
  readonly move: (move: StatusMove) => void;
}

export function useStatusMoves(): StatusMoves {
  const queryClient = useQueryClient();
  const { session, ownerOrigin, noteRefusal } = useOwnerSession();
  const line = ref<MoveLine>();
  const mutation = useMutation({
    mutationKey: OWNER_CHANGE_KEY,
    mutationFn: (move: StatusMove) => change(move, session.value?.csrf ?? ''),
    onSuccess: (outcome, move) => {
      line.value = moveLine(move, outcome, ownerOrigin);
      if (!outcome.ok) noteRefusal(outcome.problem);
    },
    onSettled: (_outcome, _error, move) => Promise.all([
      queryClient.invalidateQueries({ queryKey: TASK_LISTS_KEY }),
      queryClient.invalidateQueries({ queryKey: ['record', 'tasks', move.feature_id] }),
    ]),
  });
  // The mutation cache does not type its variables by key, so the one cast is here.
  const running = useMutationState({ filters: { mutationKey: OWNER_CHANGE_KEY, status: 'pending' },
    select: (pending) => pending.state.variables as StatusMove });
  return {
    running: computed(() => running.value),
    line,
    move: (statusMove) => {
      if (!session.value?.csrf) return;
      line.value = undefined;  // a repeated outcome must change the text, or a screen reader does not announce it again
      mutation.mutate(statusMove);
    },
  };
}
