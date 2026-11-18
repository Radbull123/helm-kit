// A list's filters live in the URL: each is read with its default, and a link changes some of them, leaving out every
// value that equals its default, so the API reads the same list from the shorter URL.
import { computed, type ComputedRef } from 'vue';
import { useRoute, useRouter, type LocationQueryValue } from 'vue-router';
import type { ListName, ListQuery } from '../api/views';
import listDefaults from './listDefaults.json';

export type HiddenField = { readonly name: string; readonly value: string };
export type ListState<Name extends ListName> = {
  readonly query: ComputedRef<ListQuery<Name>>;
  readonly linkTo: (changes: Partial<ListQuery<Name>>) => string;
  readonly carried: (except: readonly (keyof ListQuery<Name>)[]) => readonly HiddenField[];
};

// JSON imports widen every string, so the generated type is asserted once, here; test_list_defaults.py holds the values to the API's.
const LIST_DEFAULTS = listDefaults as { readonly [Name in ListName]: ListQuery<Name> };

type RawValue = LocationQueryValue | LocationQueryValue[] | undefined;
type FilterValue = string | readonly string[];

// The URL's values of one key, blanks dropped: a key given once arrives from the router as a string, not a list.
function givenValues(raw: RawValue): readonly string[] {
  return [raw].flat().filter((value): value is string => typeof value === 'string' && value !== '');
}

/** One filter as the API reads it: the first non-blank value, else the default; a list default reads every value. */
export function queryValue(raw: RawValue, fallback: FilterValue): FilterValue {
  const given = givenValues(raw);
  if (Array.isArray(fallback)) return given.length > 0 ? given : fallback;
  return given[0] ?? fallback;
}

function valuesOf(value: FilterValue): readonly string[] {
  return [value].flat();
}

function sameValue(left: FilterValue, right: FilterValue): boolean {
  const leftValues = valuesOf(left);
  const rightValues = valuesOf(right);
  return leftValues.length === rightValues.length && leftValues.every((value, index) => value === rightValues[index]);
}

export function useListQuery<Name extends ListName>(list: Name): ListState<Name> {
  const route = useRoute();
  const router = useRouter();
  const defaults: Readonly<Record<string, FilterValue>> = LIST_DEFAULTS[list];

  const query = computed(() => Object.fromEntries(
    Object.entries(defaults).map(([name, fallback]) => [name, queryValue(route.query[name], fallback)]),
  ) as ListQuery<Name>);

  const offDefault = (current: Readonly<Record<string, FilterValue>>): [string, FilterValue][] =>
    Object.entries(current).filter(([name, value]) => !sameValue(value, defaults[name] ?? ''));  // every name has a default; the fallback only satisfies the index type

  return {
    query,
    linkTo: (changes) => {
      const kept = Object.fromEntries(offDefault({ ...query.value, ...changes } as Readonly<Record<string, FilterValue>>)
        .map(([name, value]) => [name, [...valuesOf(value)]]));
      return router.resolve({ path: route.path, query: kept }).fullPath;
    },
    carried: (except) => offDefault(query.value as Readonly<Record<string, FilterValue>>)
      .filter(([name]) => !(except as readonly string[]).includes(name))
      .flatMap(([name, value]) => valuesOf(value).map((single) => ({ name, value: single }))),
  };
}
