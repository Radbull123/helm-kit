// A list screen's reads: its rows, and once more per counted filter with only that filter left out. Each is a
// useResource, so equal requests share one Vue Query key and the last good value stays while the next loads.
import { computed, type ComputedRef } from 'vue';
import type { ApiProblem } from '../api/client';
import { firstProblem } from '../api/problems';
import type { Resource } from '../api/resources';
import type { CountedRequests, FacetItems } from '../lists/facets';
import { useResource, type ResourceState } from './useResource';

/** What a listed read answers: its items, the records of one collection or the waiting list's entries. */
export interface ListedReply<Item> {
  readonly items: readonly Item[];
}

export interface CountedList<Item, Facet extends string> {
  readonly rows: ComputedRef<readonly Item[] | undefined>;
  readonly facets: ComputedRef<FacetItems<Facet, Item>>;
  readonly problem: ComputedRef<ApiProblem | undefined>;
}

interface FacetRead<Item, Facet extends string> {
  readonly name: Facet;
  readonly read: ResourceState<ListedReply<Item>>;
}

// Each counted filter's items once its read has answered; a filter still loading has none, so its chips show no count yet.
function facetItemsOf<Item, Facet extends string>(facetReads: readonly FacetRead<Item, Facet>[]): FacetItems<Facet, Item> {
  const items: Partial<Record<Facet, readonly Item[]>> = {};
  for (const { name, read } of facetReads) {
    const reply = read.value.value;
    if (reply !== undefined) items[name] = reply.items;
  }
  return items;
}

export function useCountedList<Query, Item, Facet extends string>(
  resourceOf: (query: Query) => Resource<ListedReply<Item>>, facetNames: readonly Facet[], requests: () => CountedRequests<Query, Facet>,
): CountedList<Item, Facet> {
  const rows = useResource(() => resourceOf(requests().rows));
  const facetReads = facetNames.map((name) => ({ name, read: useResource(() => resourceOf(requests().facets[name])) }));
  return {
    rows: computed(() => rows.value.value?.items),
    facets: computed(() => facetItemsOf(facetReads)),
    problem: computed(() => firstProblem([rows.problem.value, ...facetReads.map(({ read }) => read.problem.value)])),
  };
}
