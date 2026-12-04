// A list screen's state is its address: which filters it offers, read from the query and written back; nothing else is kept.
import type { LocationQuery } from 'vue-router';

/** The API's bound on a filter text (api/queries.py); the generated types do not carry it, so text is cut here first. */
export const FILTER_TEXT_MAX = 200;
/** What a switch writes in the address when it is on, as the old pages' `?retired=1` and `?blocking=1`. */
export const SWITCH_ON = '1';

export type AddressField =
  | { readonly kind: 'choice'; readonly values: readonly string[]; readonly fallback: string }
  | { readonly kind: 'switch'; readonly on: string }
  | { readonly kind: 'text' }
  | { readonly kind: 'name' };
export type AddressSpec = Readonly<Record<string, AddressField>>;
type ChosenValue<Field> = Field extends { readonly kind: 'switch' } ? boolean
  : Field extends { readonly values: readonly (infer Value)[]; readonly fallback: infer Fallback } ? Value | Fallback
    : string;
export type Chosen<Spec extends AddressSpec> = { readonly [Name in keyof Spec]: ChosenValue<Spec[Name]> };
type Address = Readonly<Record<string, string>>;

// The first value given that is not blank, as the old pages read a repeated name.
function writtenIn(query: LocationQuery, name: string): string {
  const value = query[name];
  const values = Array.isArray(value) ? value : [value];
  return values.find((item): item is string => typeof item === 'string' && item !== '') ?? '';
}

// Characters as the API counts them: code points, so a character outside the basic plane is never cut in half.
function characters(text: string): readonly string[] {
  return Array.from(text);
}

function readField(written: string, field: AddressField): string | boolean {
  switch (field.kind) {
    case 'choice':
      return field.values.includes(written) ? written : field.fallback;
    case 'switch':
      return written === field.on;
    case 'text':
      return characters(written.trim()).slice(0, FILTER_TEXT_MAX).join('');
    case 'name':
      return characters(written).length <= FILTER_TEXT_MAX ? written : '';
  }
}

export function readChosen<Spec extends AddressSpec>(query: LocationQuery, spec: Spec): Chosen<Spec> {
  const chosen = Object.entries(spec).map(([name, field]) => [name, readField(writtenIn(query, name), field)]);
  return Object.fromEntries(chosen) as Chosen<Spec>;
}

function writtenField(value: string | boolean, field: AddressField): string {
  switch (field.kind) {
    case 'choice':
      return value === field.fallback ? '' : String(value);
    case 'switch':
      return value === true ? field.on : '';
    case 'text':
    case 'name':
      return String(value);
  }
}

/** The address of the chosen filters: only what differs from the screen's default, so a default address stays bare. */
export function addressOf<Spec extends AddressSpec>(chosen: Chosen<Spec>, spec: Spec): Address {
  const values = chosen as Readonly<Record<string, string | boolean>>;
  const address: Record<string, string> = {};
  for (const [name, field] of Object.entries(spec)) {
    const written = writtenField(values[name] ?? '', field);
    if (written !== '') address[name] = written;
  }
  return address;
}

export function hrefOf(path: string, address: Address): string {
  const query = new URLSearchParams(address).toString();
  return query === '' ? path : `${path}?${query}`;
}
