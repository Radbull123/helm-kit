import { flushPromises, mount } from '@vue/test-utils';
import { expect, test } from 'vitest';
import { defineComponent } from 'vue';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { ListName } from '../api/views';
import listDefaults from './listDefaults.json';
import { useListQuery, type HiddenField } from './useListQuery';

const LIST_PATH = '/list';
const Blank = defineComponent({ render: () => null });  // no template: the runtime build has no compiler
// One filter per list moved off its default; waiting's `type` is the one that holds several values.
const MOVED: { readonly [Name in ListName]: { readonly name: string; readonly value: string | readonly string[] } } = {
  board: { name: 'status', value: 'done' },
  questions: { name: 'priority', value: 'P1' },
  decisions: { name: 'dir', value: 'asc' },
  waiting: { name: 'type', value: ['decision'] },
};
// Every list seen through one loose shape, so one test can name its filters by string.
type LooseList = {
  readonly query: { readonly value: Readonly<Record<string, unknown>> };
  readonly linkTo: (changes: Readonly<Record<string, unknown>>) => string;
  readonly carried: (except: readonly string[]) => readonly HiddenField[];
};

async function listOn(list: ListName, path: string): Promise<LooseList> {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: LIST_PATH, component: Blank }] });
  await router.push(path);
  const held: { state?: LooseList } = {};
  mount(defineComponent({ setup() { held.state = useListQuery(list) as unknown as LooseList; return () => null; } }),
        { global: { plugins: [router] } });
  await flushPromises();
  if (held.state === undefined) throw new Error('the probe did not mount');
  return held.state;
}

test.each(Object.keys(MOVED) as ListName[])('useListQuery__when_a_%s_filter_goes_through_the_url__then_only_values_off_their_defaults_are_in_it', async (list) => {
  const { name, value } = MOVED[list];
  const fallback = (listDefaults[list] as Readonly<Record<string, unknown>>)[name];

  const movedLink = (await listOn(list, LIST_PATH)).linkTo({ [name]: value });
  const back = await listOn(list, movedLink);

  expect(movedLink).toBe(`${LIST_PATH}?${name}=${[value].flat()[0]}`);
  expect(back.query.value[name]).toEqual(value);
  expect(back.linkTo({ [name]: fallback })).toBe(LIST_PATH);
});

test.each([
  ['questions', '/list?priority=P1&state=open&q=retry', [{ name: 'priority', value: 'P1' }]],
  ['decisions', '/list?by=lead&dir=desc&q=retry', [{ name: 'by', value: 'lead' }]],
] as const)('useListQuery__when_the_%s_words_filter_is_drawn__then_it_carries_only_the_other_filters_off_their_defaults', async (list, path, hidden) => {
  expect((await listOn(list, path)).carried(['q'])).toEqual(hidden);
});

test.each([
  ['a blank value', '/list?state=', 'open'],
  ['a blank value before a given one', '/list?state=&state=all', 'all'],
  ['repeated values', '/list?state=all&state=answered', 'all'],
] as const)('useListQuery__when_the_url_holds_%s_for_a_single_value_filter__then_blanks_are_ignored_and_the_first_value_wins', async (_case, path, state) => {
  expect((await listOn('questions', path)).query.value.state).toBe(state);
});
