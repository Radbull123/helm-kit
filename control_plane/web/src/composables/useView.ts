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
}

export function useView<Envelope extends ViewEnvelope>(source: MaybeRefOrGetter<ViewSource<Envelope>>): ViewState<Envelope> {
  const query = useQuery<Envelope, ApiError>({
    queryKey: computed(() => toValue(source).key),
    queryFn: async ({ signal }) => {
      const result = await settle(toValue(source).load(signal));
      if (!result.ok) throw result.error;  // Vue Query learns of a failure only from a rejection
      return result.envelope;
    },
    placeholderData: keepPreviousData,
    retry: (failureCount, error) => error.kind === 'server-down' && failureCount < SERVER_DOWN_RETRIES,
  });
  return {
    view: computed(() => query.data.value?.view),
    meta: computed(() => query.data.value?.meta),
    error: computed(() => query.error.value ?? undefined),
  };
}
