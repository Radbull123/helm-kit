// A list screen's state is its address: which filters it offers, read from the query and written back; nothing else is kept.
import type { LocationQuery } from 'vue-router';

/** The API's bound on a filter text (api/queries.py); the generated types do not carry it, so text is cut here first. */
export const FILTER_TEXT_MAX = 200;
/** What a switch writes in the address when it is on, as the old pages' `?retired=1` and `?blocking=1`. */
export const SWITCH_ON = '1';
/** A label's form: the API's LABEL_FORM (api/queries.py) and the CLI's LABEL_PATTERN (src/harness_core/harness.py) say the same. */
export const LABEL_FORM = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
/** The address field every list screen reads its label from. */
export const LABEL_FIELD = { kind: 'label' } as const;
/** The address field every list screen reads its retired switch from. */
export const RETIRED_FIELD = { kind: 'switch', on: SWITCH_ON } as const;

export type AddressField =
  | { readonly kind: 'choice'; readonly values: readonly string[]; readonly fallback: string }
  | { readonly kind: 'choices'; readonly values: readonly string[] }
  | { readonly kind: 'switch'; readonly on: string }
  | { readonly kind: 'text' }
  | { readonly kind: 'name' }
  | { readonly kind: 'label' };
export type AddressSpec = Readonly<Record<string, AddressField>>;
type ChosenValue<Field> = Field extends { readonly kind: 'switch' } ? boolean
  : Field extends { readonly kind: 'choices'; readonly values: readonly (infer Value)[] } ? readonly Value[]
    : Field extends { readonly values: readonly (infer Value)[]; readonly fallback: infer Fallback } ? Value | Fallback
      : string;
export type Chosen<Spec extends AddressSpec> = { readonly [Name in keyof Spec]: ChosenValue<Spec[Name]> };
type ChosenField = string | boolean | readonly string[];
type Address = Readonly<Record<string, string | readonly string[]>>;

// Every value given that is not blank, in the order written.
function writtenValues(query: LocationQuery, name: string): readonly string[] {
  const value = query[name];
  const values = Array.isArray(value) ? value : [value];
  return values.filter((item): item is string => typeof item === 'string' && item !== '');
}

// Characters as the API counts them: code points, so a character outside the basic plane is never cut in half.
function characters(text: string): readonly string[] {
  return Array.from(text);
}

/** Whether the API would take this text as a label; the length is checked first, so the pattern only sees short text. */
export function isLabel(text: string): boolean {
  return characters(text).length <= FILTER_TEXT_MAX && LABEL_FORM.test(text);
}

function readField(query: LocationQuery, name: string, field: AddressField): ChosenField {
  // The first value given that is not blank, as the old pages read a repeated name.
  const given = writtenValues(query, name);
  const written = given[0] ?? '';
  switch (field.kind) {
    case 'choice':
      return field.values.includes(written) ? written : field.fallback;
    case 'choices': {
      // Every offered value given, in the offered order, as the old waiting page read its repeated `type`.
      return field.values.filter((value) => given.includes(value));
    }
    case 'switch':
      return written === field.on;
    case 'text':
      return characters(written.trim()).slice(0, FILTER_TEXT_MAX).join('');
    case 'name':
      return characters(written).length <= FILTER_TEXT_MAX ? written : '';
    case 'label':
      return isLabel(written) ? written : '';
  }
}

export function readChosen<Spec extends AddressSpec>(query: LocationQuery, spec: Spec): Chosen<Spec> {
  const chosen = Object.entries(spec).map(([name, field]) => [name, readField(query, name, field)]);
  return Object.fromEntries(chosen) as Chosen<Spec>;
}

function writtenField(value: ChosenField, field: AddressField): string | readonly string[] {
  switch (field.kind) {
    case 'choice':
      return value === field.fallback ? '' : String(value);
    case 'choices':
      return Array.isArray(value) ? value : [];
    case 'switch':
      return value === true ? field.on : '';
    case 'text':
    case 'name':
    case 'label':
      return String(value);
  }
}

/** The address of the chosen filters: only what differs from the screen's default, so a default address stays bare. */
export function addressOf<Spec extends AddressSpec>(chosen: Chosen<Spec>, spec: Spec): Address {
  const values = chosen as Readonly<Record<string, ChosenField>>;
  const address: Record<string, string | readonly string[]> = {};
  for (const [name, field] of Object.entries(spec)) {
    const written = writtenField(values[name] ?? '', field);
    if (written.length > 0) address[name] = written;
  }
  return address;
}

/** A repeated name is written once per value, in order: `?type=a&type=b`. */
export function hrefOf(path: string, address: Address): string {
  const pairs = Object.entries(address).flatMap(([name, value]) => (typeof value === 'string' ? [[name, value]] : value.map((item) => [name, item])));
  const query = new URLSearchParams(pairs).toString();
  return query === '' ? path : `${path}?${query}`;
}

const LABEL_PARAMETER = 'label';
const LABEL_ADDRESS = { [LABEL_PARAMETER]: LABEL_FIELD } as const satisfies AddressSpec;

/** The address's label, for the frame, which knows no screen's address. */
export function chosenLabel(query: LocationQuery): string {
  return readChosen(query, LABEL_ADDRESS).label;
}

/** An href with the label added as one more query parameter, or unchanged when there is none. */
export function withLabel(href: string, label: string): string {
  if (label === '') return href;
  return `${href}${href.includes('?') ? '&' : '?'}${new URLSearchParams({ [LABEL_PARAMETER]: label })}`;
}
