// One chip of a filter row: what it says, the list it links to, whether it is the current choice, and how many records it would show.
export type FilterChip = { readonly text: string; readonly to: string; readonly active: boolean; readonly count?: number };
export type FilterGroup = { readonly name: string; readonly chips: readonly FilterChip[] };

export function filterChip(text: string, to: string, active: boolean, count?: number): FilterChip {
  return { text, to, active, count };
}

export const NO_PRIORITY = 'none';

/** A priority row's chips, one per key the server counted; "none" shows only when some record has no priority or it is the chosen one. */
export function priorityChips<Priority extends string>(
  counts: Readonly<Record<string, number>> | undefined, chosen: string, linkTo: (priority: Priority) => string,
): FilterChip[] {
  // The server's keys are the priority filters it accepts (PRIORITY_FILTERS); its model types them as text.
  const counted = Object.entries(counts ?? {}) as [Priority, number][];
  return counted
    .filter(([name, count]) => name !== NO_PRIORITY || count > 0 || chosen === name)
    .map(([name, count]) => filterChip(name, linkTo(name), chosen === name, count));
}
