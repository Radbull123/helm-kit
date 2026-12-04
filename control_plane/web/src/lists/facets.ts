// A list's counted filters: each chip row is counted from the rows' own request with only its filter left out, so
// equal requests share one read and a screen opened with its defaults asks once or twice, not once per row.
import type { RecordSummary } from '../api/resources';

export interface CountedRequests<Query, Facet extends string> {
  readonly rows: Query;
  readonly facets: Readonly<Record<Facet, Query>>;
}
export type FacetItems<Facet extends string, Item = RecordSummary> = Readonly<Partial<Record<Facet, readonly Item[]>>>;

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

export interface Chip {
  readonly text: string;
  readonly href: string;
  readonly active: boolean;
  readonly count: number | undefined;
}
export interface ChipRow {
  readonly label: string;
  readonly chips: readonly Chip[];
}

export function countBy<Item, Group extends string>(items: readonly Item[], groupOf: (item: Item) => Group | null): Readonly<Partial<Record<Group, number>>> {
  const counts: Partial<Record<Group, number>> = {};
  for (const item of items) {
    const group = groupOf(item);
    if (group !== null) counts[group] = (counts[group] ?? 0) + 1;
  }
  return counts;
}

/** The modules a list offers: memory's, and those of the records its module chips count, sorted. */
export function offeredModules(memoryModules: readonly string[], moduleFacet: readonly RecordSummary[] | undefined): readonly string[] {
  const named = [...memoryModules, ...(moduleFacet ?? []).map((item) => item.module)];
  return [...new Set(named)].filter((name) => name !== '').sort();
}

/** The module the screen may send: the address's when offered, none when not, and null until the reads that tell have answered. */
export function offeredModule(written: string, memoryModules: readonly string[] | undefined, moduleFacet: readonly RecordSummary[] | undefined): string | null {
  if (written === '') return '';
  if (offeredModules(memoryModules ?? [], moduleFacet).includes(written)) return written;
  return memoryModules === undefined || moduleFacet === undefined ? null : '';
}
