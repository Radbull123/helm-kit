// One Vue Query query per view: the previous view stays while the next loads, and a failure is one of the API's problems.
import { keepPreviousData, useQuery } from '@tanstack/vue-query';
import { computed, toValue, type ComputedRef, type MaybeRefOrGetter } from 'vue';
import { settle, type ApiError, type Meta, type ViewEnvelope } from '../api/client';
import type { ViewSource } from '../api/views';

const SERVER_DOWN_RETRIES = 2;  // a restarting server answers within these; the other problems never heal by asking again

export interface ViewState<Envelope extends ViewEnvelope> {
  readonly view: ComputedRef<Envelope['view'] | undefined>;
  readonly meta: ComputedRef<Meta | undefined>;
  readonly error: ComputedRef<ApiError | undefined>;
  /** When the last load finished, in milliseconds; it moves on every load, also when the data came back equal. */
  readonly dataUpdatedAt: ComputedRef<number>;
}

export function useView<Envelope extends ViewEnvelope>(source: MaybeRefOrGetter<ViewSource<Envelope>>): ViewState<Envelope> {
  // One value holds the key and the fetch of the same source, so a refetch of an old key reads that key's own source.
  const options = computed(() => {
    const current = toValue(source);
    return {
      queryKey: current.key,
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const result = await settle(current.load(signal));
        if (!result.ok) throw result.error;  // Vue Query learns of a failure only from a rejection
        return result.envelope;
      },
      placeholderData: keepPreviousData,
      retry: (failureCount: number, error: ApiError) => error.kind === 'server-down' && failureCount < SERVER_DOWN_RETRIES,
    };
  });
  const query = useQuery<Envelope, ApiError>(options);
  return {
    view: computed(() => query.data.value?.view),
    meta: computed(() => query.data.value?.meta),
    error: computed(() => query.error.value ?? undefined),
    dataUpdatedAt: computed(() => query.dataUpdatedAt.value),
  };
}
