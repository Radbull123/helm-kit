// The design book's rules, entered by the app's router at /design with no Vue Query: a part that reads cannot mount here.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { createMemoryHistory, RouterView } from 'vue-router';
import { api } from '../api/client';
import { DESIGN_PATH } from '../paths';
import { createAppRouter } from '../router';

type BookAction = (book: VueWrapper) => Promise<unknown>;

const OPENED: BookAction = () => Promise.resolve();

afterEach(() => {
  vi.restoreAllMocks();
});

async function openBook(provide: Readonly<Record<symbol, unknown>> = {}): Promise<VueWrapper> {
  const router = createAppRouter(createMemoryHistory());
  await router.push(DESIGN_PATH);
  await router.isReady();
  const book = mount(RouterView, { global: { plugins: [router], provide } });
  await flushPromises();
  return book;
}

// The spies only watch: nothing is answered in the API's place.
test.each<[string, BookAction]>([
  ['opened at its address', OPENED],
])('designBook__when_%s__then_nothing_reaches_the_api', async (_case, act) => {
  const asked = [vi.spyOn(api, 'GET'), vi.spyOn(api, 'POST'), vi.spyOn(globalThis, 'fetch')];
  const book = await openBook();

  await act(book);
  await flushPromises();

  expect([book.get('h1').text(), asked.map((spy) => spy.mock.calls.length)]).toEqual(['Design book', [0, 0, 0]]);
});
