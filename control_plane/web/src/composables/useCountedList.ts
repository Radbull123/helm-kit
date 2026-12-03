// A list screen's reads: its rows, and once more per counted filter with only that filter left out. Each is a
// useResource, so equal requests share one Vue Query key and the last good value stays while the next loads.
import { computed, type ComputedRef } from 'vue';
import type { ApiProblem } from '../api/client';
import { firstProblem } from '../api/problems';
import { collectionResource, type CollectionReply, type ListedCollection, type ListQueries, type RecordReply, type RecordSummary } from '../api/resources';
import type { CountedRequests, FacetItems } from '../lists/facets';
import { useResource, type ResourceState } from './useResource';

export interface CountedList<Facet extends string> {
  readonly rows: ComputedRef<readonly RecordReply[] | undefined>;
  readonly facets: ComputedRef<FacetItems<Facet>>;
  readonly problem: ComputedRef<ApiProblem | undefined>;
}

interface FacetRead<Facet extends string> {
  readonly name: Facet;
  readonly read: ResourceState<CollectionReply>;
}

// Each counted filter's items once its read has answered; a filter still loading has none, so its chips show no count yet.
function facetItemsOf<Facet extends string>(facetReads: readonly FacetRead<Facet>[]): FacetItems<Facet> {
  const items: Partial<Record<Facet, readonly RecordSummary[]>> = {};
  for (const { name, read } of facetReads) {
    const reply = read.value.value;
    if (reply !== undefined) items[name] = reply.items;
  }
  return items;
}

export function useCountedList<Collection extends ListedCollection, Facet extends string>(
  collection: Collection, facetNames: readonly Facet[], requests: () => CountedRequests<ListQueries[Collection], Facet>,
): CountedList<Facet> {
  const rows = useResource(() => collectionResource(collection, requests().rows));
  const facetReads = facetNames.map((name) => ({ name, read: useResource(() => collectionResource(collection, requests().facets[name])) }));
  return {
    rows: computed(() => rows.value.value?.items),
    facets: computed(() => facetItemsOf(facetReads)),
    problem: computed(() => firstProblem([rows.problem.value, ...facetReads.map(({ read }) => read.problem.value)])),
  };
}
