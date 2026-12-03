// A list's counted filters: each chip row is counted from the rows' own request with only its filter left out, so
// equal requests share one read and a screen opened with its defaults asks once or twice, not once per row.
import type { RecordSummary } from '../api/resources';

export interface CountedRequests<Query, Facet extends string> {
  readonly rows: Query;
  readonly facets: Readonly<Record<Facet, Query>>;
}
export type FacetItems<Facet extends string> = Readonly<Partial<Record<Facet, readonly RecordSummary[]>>>;

export function withoutFilter<Query extends object>(query: Query, ...names: readonly (keyof Query & string)[]): Query {
  const leftOut: readonly string[] = names;
  return Object.fromEntries(Object.entries(query).filter(([name]) => !leftOut.includes(name))) as Query;
}

/** Each counted filter's request: the rows' own without the parameter that filter sets. */
export function facetsOf<Query extends object, Facet extends string>(
  rows: Query, parameters: Readonly<Record<Facet, keyof Query & string>>,
): Readonly<Record<Facet, Query>> {
  const facets = Object.entries(parameters).map(([facet, parameter]) => [facet, withoutFilter(rows, parameter as keyof Query & string)]);
  return Object.fromEntries(facets) as Record<Facet, Query>;
}
