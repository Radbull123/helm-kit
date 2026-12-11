// A list's counted filters: each chip row is counted from the rows' own request with only its filter left out, so
// equal requests share one read and a screen opened with its defaults asks once or twice, not once per row.
import type { RecordSummary } from '../api/resources';
import { labelWordsOf } from '../record/recordLabels';
import { isLabel } from './listAddress';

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

const LABEL_ROW = 'Label';
const ALL_LABELS_CHIP = 'all';

// Each label-form word once per record that carries it, lower-cased: the form the server's filter compares.
function labelCounts(records: readonly RecordSummary[]): ReadonlyMap<string, number> {
  const counts = new Map<string, number>();
  for (const record of records) {
    for (const label of new Set(labelWordsOf(record).map((word) => word.toLowerCase()).filter(isLabel))) {
      counts.set(label, (counts.get(label) ?? 0) + 1);
    }
  }
  return counts;
}

// The most used first, then by name in code-point order, as `harness labels` prints them.
function mostUsedFirst(counts: ReadonlyMap<string, number>): readonly string[] {
  return [...counts.keys()].sort((first, second) => (counts.get(second) ?? 0) - (counts.get(first) ?? 0) || (first < second ? -1 : 1));
}

const RETIRED_ROW = 'Retired';
const SHOW_RETIRED_CHIP = 'show retired';

/** The one switch that shows retired records: a single chip, active when they are shown, with a count when the caller has one. */
export function retiredRow(on: boolean, href: string, count?: number): ChipRow {
  return { label: RETIRED_ROW, chips: [{ text: SHOW_RETIRED_CHIP, href, active: on, count }] };
}

/** The Label chips: each label the records carry, counted, and the chosen one even when none carries it; no row when there is none to offer. */
export function labelRow(chosen: string, records: readonly RecordSummary[] | undefined, hrefFor: (label: string) => string): ChipRow | null {
  const counts = records === undefined ? undefined : labelCounts(records);
  const carried = counts === undefined ? [] : mostUsedFirst(counts);
  const offered = chosen === '' || carried.includes(chosen) ? carried : [...carried, chosen];
  if (offered.length === 0) return null;
  const chip = (text: string, label: string, count: number | undefined): Chip => ({ text, href: hrefFor(label), active: chosen === label, count });
  return { label: LABEL_ROW, chips: [chip(ALL_LABELS_CHIP, '', undefined), ...offered.map((label) => chip(label, label, counts && (counts.get(label) ?? 0)))] };
}
