// What every owner part reads: whether owner writes are on, and, on the owner host only, this browser's login; an unlock or a lock
// puts the reply it answered with in place, so every part shows the new state at once.
import { useQueryClient } from '@tanstack/vue-query';
import { computed, inject, type ComputedRef } from 'vue';
import type { ApiProblem } from '../api/client';
import { accessResource, OWNER_SESSION_KEY, ownerSessionResource, type AccessReply, type OwnerSessionReply } from '../api/owner';
import { isOwnerHost, ownerOrigin, PAGE_PLACE } from '../owner/ownerOrigin';
import type { RefusalReason } from '../owner/ownerSentences';
import { useResource } from './useResource';

const LOGIN_GONE_REASONS: ReadonlySet<string> = new Set<RefusalReason>(['session', 'csrf']);

/** Whether the login or its token was gone: the gate refused, so nothing was written. */
export function saysLoginGone(problem: ApiProblem): boolean {
  return problem.kind === 'refused' && problem.reason !== undefined && LOGIN_GONE_REASONS.has(problem.reason);
}

export interface OwnerSessionState {
  readonly access: ComputedRef<AccessReply | undefined>;
  readonly session: ComputedRef<OwnerSessionReply | undefined>;
  readonly problem: ComputedRef<ApiProblem | undefined>;
  readonly onOwnerHost: boolean;
  /** On the owner host, with owner writes on and a live login: the only state in which a page offers a write. */
  readonly canWrite: ComputedRef<boolean>;
  readonly ownerOrigin: string;
  readonly adopt: (reply: OwnerSessionReply) => void;
  /** A refusal that says the login or its token is gone makes every part read the login again; one by harness owner, the target replied to. */
  readonly noteRefusal: (problem: ApiProblem, repliedTo?: readonly unknown[]) => void;
}

export function useOwnerSession(): OwnerSessionState {
  const place = inject(PAGE_PLACE, () => window.location, true);
  const onOwnerHost = isOwnerHost(place);
  const queryClient = useQueryClient();
  const { value: access, problem: accessProblem } = useResource(accessResource);
  // Off the owner host the session read would only be refused for its host, and without a key it does not exist.
  const { value: session, problem: sessionProblem } = useResource(ownerSessionResource, () => onOwnerHost && access.value?.writes === 'on');
  return {
    access,
    session,
    problem: computed(() => accessProblem.value ?? sessionProblem.value),
    onOwnerHost,
    canWrite: computed(() => onOwnerHost && access.value?.writes === 'on' && session.value?.state === 'unlocked'),
    ownerOrigin: ownerOrigin(place),
    adopt: (reply) => {
      queryClient.setQueryData(OWNER_SESSION_KEY, reply);
    },
    noteRefusal: (problem, repliedTo) => {
      if (saysLoginGone(problem)) void queryClient.invalidateQueries({ queryKey: OWNER_SESSION_KEY });
      if (problem.kind === 'refused' && problem.reason === 'cli' && repliedTo !== undefined) void queryClient.invalidateQueries({ queryKey: repliedTo });
    },
  };
}
