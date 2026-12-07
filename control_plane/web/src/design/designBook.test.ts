// The design book's rules, entered by the app's router at /design with no Vue Query: a part that reads cannot mount here.
import { QueryClient, VUE_QUERY_CLIENT } from '@tanstack/vue-query';
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { computed, type Component } from 'vue';
import { createMemoryHistory, RouterView } from 'vue-router';
import { api } from '../api/client';
import { problemSentence } from '../api/problems';
import RecordGlance from '../cards/RecordGlance.vue';
import { fakeCardTimers } from '../cards/hoverCardRuns';
import Label from '../components/Label.vue';
import { HOVER_CARD_READER } from '../components/hoverCardReader';
import { LABEL_LOOKS, PILL_DEFAULT_LOOK, PILL_LOOKS, PRI_DEFAULT_LOOK, PRI_LOOKS } from '../components/looks';
import Pill from '../components/Pill.vue';
import Pri from '../components/Pri.vue';
import { OPEN_DELAY_MS } from '../composables/useHoverCard';
import { FRAME_PROBLEM_SENTENCE } from '../frameProblem';
import { DESIGN_PATH } from '../paths';
import { createAppRouter } from '../router';
import { colourTokens } from './samples';

type BookAction = (book: VueWrapper) => Promise<unknown>;

/** The book section whose data-parts names the part. */
const sectionOf = (name: string): string => `section[data-parts~="${name}"]`;

const OPENED: BookAction = () => Promise.resolve();
const PRESS_SAMPLE_FILTER: BookAction = (book) => book.get(`${sectionOf('TextFilter')} form`).trigger('submit');
const PRESS_SAMPLE_LOCK: BookAction = (book) => book.get(`${sectionOf('OwnerAccess')} button`).trigger('click');

// The reader App.vue provides, and a Vue Query to read with as the app has one: with both here, only the book's own
// provide keeps its sample ids plain, and a read that slips through is counted by the spies, not thrown.
const AS_THE_APP_PROVIDES: Readonly<Record<string | symbol, unknown>> = {
  [HOVER_CARD_READER as symbol]: RecordGlance,
  [VUE_QUERY_CLIENT]: new QueryClient(),
};
const POINT_AT_SAMPLE_ID: BookAction = async (book) => {
  fakeCardTimers();
  // The section's first link is the RecordLink sample; the HoverCard samples follow it.
  const sampleId = book.get(`${sectionOf('RecordLink')} a`);
  await sampleId.trigger('pointerenter', { pointerType: 'mouse' });
  await sampleId.trigger('focusin');
  await vi.advanceTimersByTimeAsync(OPEN_DELAY_MS);
};

// openapi-fetch copies globalThis.fetch when a client is made, so this stands first to watch a client made at import time too.
// A plain list, not vi.fn: Vitest clears a mock's calls when a test starts, after the imports have run.
const fetchedInputs = vi.hoisted(() => {
  const inputs: unknown[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (...args: Parameters<typeof fetch>) => {
    inputs.push(args[0]);
    return realFetch(...args);
  };
  return inputs;
});

// Each case starts with the fetches made at import time and none from an earlier case, so one stray fetch reddens only its own case.
let importTimeFetchCount: number | undefined;
beforeEach(() => {
  importTimeFetchCount ??= fetchedInputs.length;
  fetchedInputs.length = importTimeFetchCount;
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

async function openBook(provide: Readonly<Record<string | symbol, unknown>> = {}): Promise<VueWrapper> {
  const router = createAppRouter(createMemoryHistory());
  await router.push(DESIGN_PATH);
  await router.isReady();
  const book = mount(RouterView, { global: { plugins: [router], provide } });
  await flushPromises();
  return book;
}

// The spies only watch: nothing is answered in the API's place.
test.each<[string, BookAction, Readonly<Record<string | symbol, unknown>>]>([
  ['opened at its address', OPENED, {}],
  ['its sample Filter is pressed', PRESS_SAMPLE_FILTER, {}],
  ['its sample Lock is pressed', PRESS_SAMPLE_LOCK, {}],
  ['a sample record id is pointed at and focused', POINT_AT_SAMPLE_ID, AS_THE_APP_PROVIDES],
])('designBook__when_%s__then_nothing_reaches_the_api', async (_case, act, provide) => {
  const asked = [vi.spyOn(api, 'GET'), vi.spyOn(api, 'POST')];
  const book = await openBook(provide);

  await act(book);
  await flushPromises();

  expect([book.get('h1').text(), [...asked.map((spy) => spy.mock.calls.length), fetchedInputs.length]]).toEqual(['Design book', [0, 0, 0]]);
});

/** The part's instances drawn inside a book section whose data-parts names it. */
function instancesInOwnSection(book: VueWrapper, part: Component, name: string): VueWrapper[] {
  const sections = book.findAll(sectionOf(name)).map((section) => section.element);
  return book.findAllComponents(part).filter((found) => sections.some((section) => section.contains(found.element)));
}

interface LookMapCase {
  readonly name: string;
  readonly part: Component;
  readonly prop: string;
  readonly looks: Readonly<Record<string, string>>;
  readonly fallbackLook: string | undefined;
}

// The expected entries are the map's own keys, not the book's list of them.
test.each<LookMapCase>([
  { name: 'Pill', part: Pill, prop: 'status', looks: PILL_LOOKS, fallbackLook: PILL_DEFAULT_LOOK },
  { name: 'Label', part: Label, prop: 'hue', looks: LABEL_LOOKS, fallbackLook: undefined },
  { name: 'Pri', part: Pri, prop: 'priority', looks: PRI_LOOKS, fallbackLook: PRI_DEFAULT_LOOK },
])('designBook__when_a_part_picks_its_look_from_a_map__then_every_entry_and_the_fallback_are_drawn_in_their_look ($name)', async ({ name, part, prop, looks, fallbackLook }) => {
  const book = await openBook();
  const instances = instancesInOwnSection(book, part, name);
  const drawn: unknown[] = instances.map((found) => (found.props() as Readonly<Record<string, unknown>>)[prop]);
  const listed: unknown[] = Object.keys(looks);
  // A look is a string of classes; the instance must carry each of them, so a part that ignores its map is caught.
  const wrongLook = instances.filter((found, at) => {
    const expected = looks[drawn[at] as string] ?? fallbackLook ?? '';
    return expected.split(' ').some((className) => !found.classes().includes(className));
  }).length;

  expect({ missing: listed.filter((look) => !drawn.includes(look)), fallbackDrawn: drawn.some((value) => !listed.includes(value)), wrongLook })
    .toEqual({ missing: [], fallbackDrawn: fallbackLook !== undefined, wrongLook: 0 });
});

const SHARED_PARTS = import.meta.glob<{ default: Component }>('../components/**/*.vue', { eager: true });
const PART_FILE_NAME = /([^/]+)\.vue$/;

test('designBook__when_drawn__then_every_shared_part_has_a_sample_under_its_name', async () => {
  const parts = Object.entries(SHARED_PARTS).map(([path, module]) => ({ name: PART_FILE_NAME.exec(path)?.[1] ?? path, definition: module.default }));
  const book = await openBook();

  const missing = parts.filter(({ name, definition }) => instancesInOwnSection(book, definition, name).length === 0).map(({ name }) => name);

  // At least one part found, so a glob that matches nothing cannot pass with nothing missing.
  expect([parts.length > 0, missing]).toEqual([true, []]);
});

test('designBook__when_the_frame_already_shows_a_problem__then_its_samples_still_show_it', async () => {
  // The frame's sentence is made as App.vue makes it, so rewording it cannot let the test pass without the book's own provide.
  const frameSentence = problemSentence({ kind: 'server-down' });
  const book = await openBook({ [FRAME_PROBLEM_SENTENCE as symbol]: computed(() => frameSentence) });

  expect(book.get(sectionOf('ScreenProblem')).text()).toContain(frameSentence);
});

test('designBook__when_theme_css_has_a_reset_beside_its_colours__then_only_the_declared_colour_names_are_listed', () => {
  const themeText = '--color-*: initial;\n  --color-ground: #111;\n  --color-s-red: #c33;\n  --font-sans: x;';

  expect(colourTokens(themeText)).toEqual(['ground', 's-red']);
});
