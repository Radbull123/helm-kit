// One Vue Query query per resource: the last good value stays while the next loads, unless the resource drops it, and a failure is one named problem.
import { keepPreviousData, useQuery } from '@tanstack/vue-query';
import { computed, toValue, type ComputedRef, type MaybeRefOrGetter } from 'vue';
import { settle, type ApiProblem, type ReplyOutcome } from '../api/client';
import type { Resource } from '../api/resources';

const SERVER_DOWN_RETRIES = 2;  // a restarting server answers within these; a refusal never heals by asking again

export interface ResourceState<Value> {
  readonly value: ComputedRef<Value | undefined>;
  readonly problem: ComputedRef<ApiProblem | undefined>;
}

/** What a count may be made of: nothing once the last read was refused, though the value before it stays on screen. */
export function countable<Value>({ value, problem }: ResourceState<Value>): Value | undefined {
  return problem.value?.kind === 'refused' ? undefined : value.value;
}

/** Vue Query learns of a failure only from a rejection, so a problem is thrown. */
export async function readOrThrow<Value>(call: Promise<ReplyOutcome<Value>>): Promise<Value> {
  const result = await settle(call);
  if (!result.ok) throw result.problem;
  return result.value;
}

export function retryWhileServerDown(failureCount: number, problem: ApiProblem): boolean {
  return problem.kind === 'server-down' && failureCount < SERVER_DOWN_RETRIES;
}

export function useResource<Value>(source: MaybeRefOrGetter<Resource<Value>>, enabled: MaybeRefOrGetter<boolean> = true): ResourceState<Value> {
  // One computed holds the key and the load of the same resource, so a refetch of an old key reads that key's own resource.
  const options = computed(() => {
    const current = toValue(source);
    return {
      queryKey: current.key,
      queryFn: ({ signal }: { signal: AbortSignal }) => readOrThrow(current.load(signal)),
      enabled: toValue(enabled),
      placeholderData: current.dropsPreviousValue ? undefined : keepPreviousData,
      retry: retryWhileServerDown,
    };
  });
  const query = useQuery<Value, ApiProblem>(options);
  return { value: computed(() => query.data.value), problem: computed(() => query.error.value ?? undefined) };
}
