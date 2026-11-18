// One chip of a filter row: what it says, the list it links to, whether it is the current choice, and how many records it would show.
export type FilterChip = { readonly text: string; readonly to: string; readonly active: boolean; readonly count?: number };
export type FilterGroup = { readonly name: string; readonly chips: readonly FilterChip[] };

export function filterChip(text: string, to: string, active: boolean, count?: number): FilterChip {
  return { text, to, active, count };
}
