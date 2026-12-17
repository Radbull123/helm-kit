// One Vue Query query per resource: the last good value stays while the next loads, unless the resource drops it, and a failure is one named problem.
import { keepPreviousData, useQuery } from '@tanstack/vue-query';
import { computed, toValue, type ComputedRef, type MaybeRefOrGetter } from 'vue';
import { settle, type ApiProblem } from '../api/client';
import type { Resource } from '../api/resources';

const SERVER_DOWN_RETRIES = 2;  // a restarting server answers within these; a refusal never heals by asking again

export interface ResourceState<Value> {
  readonly value: ComputedRef<Value | undefined>;
  readonly problem: ComputedRef<ApiProblem | undefined>;
}

export function useResource<Value>(source: MaybeRefOrGetter<Resource<Value>>, enabled: MaybeRefOrGetter<boolean> = true): ResourceState<Value> {
  // One computed holds the key and the load of the same resource, so a refetch of an old key reads that key's own resource.
  const options = computed(() => {
    const current = toValue(source);
    return {
      queryKey: current.key,
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const result = await settle(current.load(signal));
        if (!result.ok) throw result.problem;  // Vue Query learns of a failure only from a rejection
        return result.value;
      },
      enabled: toValue(enabled),
      placeholderData: current.dropsPreviousValue ? undefined : keepPreviousData,
      retry: (failureCount: number, problem: ApiProblem) => problem.kind === 'server-down' && failureCount < SERVER_DOWN_RETRIES,
    };
  });
  const query = useQuery<Value, ApiProblem>(options);
  return { value: computed(() => query.data.value), problem: computed(() => query.error.value ?? undefined) };
}
