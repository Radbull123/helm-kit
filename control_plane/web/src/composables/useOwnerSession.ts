// The owner's state, read once for every part that asks: off, locked, or unlocked with this login's CSRF token.
import { useQueryClient } from '@tanstack/vue-query';
import type { ComputedRef } from 'vue';
import type { ApiError } from '../api/client';
import { ownerSessionView, type OwnerSession, type OwnerSessionEnvelope } from '../api/owner';
import { useView } from './useView';

export interface OwnerSessionState {
  readonly session: ComputedRef<OwnerSession | undefined>;
  readonly error: ComputedRef<ApiError | undefined>;
  /** Takes the session an unlock or a lock answered with, so every part shows it at once. */
  readonly adopt: (envelope: OwnerSessionEnvelope) => void;
}

export function useOwnerSession(): OwnerSessionState {
  const queryClient = useQueryClient();
  const { view, error } = useView(ownerSessionView);
  return { session: view, error, adopt: (envelope) => queryClient.setQueryData(ownerSessionView.key, envelope) };
}
