// What the hover card's tests share: record links mounted as a screen draws them, inside the reader App.vue provides, with the
// app's router and a fresh Vue Query; invented records to answer with; and the fake clock the card's delays run on.
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query';
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils';
import { vi } from 'vitest';
import { defineComponent, h, type PropType } from 'vue';
import { createMemoryHistory } from 'vue-router';
import { HOVER_CARD_READER } from '../components/hoverCardReader';
import RecordLink from '../components/RecordLink.vue';
import { OPEN_DELAY_MS } from '../composables/useHoverCard';
import type { CardTarget } from '../paths';
import { reply } from '../record/replyFixtures';
import { createAppRouter } from '../router';
import RecordGlance from './RecordGlance.vue';

export const HOVER_CARD = '[data-hover-card]';
export const MOUSE = { pointerType: 'mouse' } as const;
export const TOUCH = { pointerType: 'touch' } as const;
/** Far past every delay a card has. */
export const LONG_AFTER_MS = 2_000;
const ESCAPE_KEY = 'Escape';

export const TASK: CardTarget = { kind: 'task', id: 'BIL-9001' };
export const TASK_TITLE = 'Number invoices per year';
export const TASK_ITEM = 'Every invoice carries a yearly number';
export const TASK_REPLY = reply('task', { acceptance: [`AC-billing-1: ${TASK_ITEM}`] }, { id: 'BIL-9001', title: TASK_TITLE });
export const TASK_ITEM_TARGET: CardTarget = { kind: 'acceptance', id: 'AC-billing-1', task: 'BIL-9001' };
export const QUESTION: CardTarget = { kind: 'question', id: 'Q-billing-9001' };
export const QUESTION_TITLE = 'How are invoices numbered?';
export const QUESTION_REPLY = reply('question', {}, { id: 'Q-billing-9001', title: QUESTION_TITLE,
  sections: [{ name: 'Question', text: 'Per year or per customer?' }] });
export const TASK_ROUTE = 'GET /api/tasks/{record_id}';
export const QUESTION_ROUTE = 'GET /api/questions/{record_id}';

/** Only the card's own timers are faked: flushPromises waits on setImmediate, which stays real. */
export function fakeCardTimers(): void {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
}

/** Record links side by side, inside the frame's reader; attached to the document so focus and Esc behave as on a page. */
export async function mountLinks(targets: readonly CardTarget[]): Promise<VueWrapper> {
  const router = createAppRouter(createMemoryHistory());
  await router.push('/');
  const queryClient = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  const host = defineComponent({
    props: { targets: { type: Array as PropType<readonly CardTarget[]>, required: true } },
    setup: (props) => () => h('div', props.targets.map((target) => h(RecordLink, { target }, () => target.id))),
  });
  return mount(host, {
    props: { targets },
    attachTo: document.body,
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]], provide: { [HOVER_CARD_READER as symbol]: RecordGlance } },
  });
}

/** The page's own link to a target, never one drawn inside a card. */
export function linkTo(wrapper: VueWrapper, target: CardTarget): DOMWrapper<HTMLAnchorElement> {
  const link = wrapper.findAll('a').find((found) => found.text() === target.id && found.element.closest(HOVER_CARD) === null);
  if (link === undefined) throw new Error(`no link to ${target.id}`);
  return link;
}

/** The fake clock moved on by ms, then every promise that let start is settled and drawn. */
export async function waited(ms: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

export async function pointAt(wrapper: VueWrapper, target: CardTarget): Promise<void> {
  await linkTo(wrapper, target).trigger('pointerenter', MOUSE);
  await waited(OPEN_DELAY_MS);
}

export function pressEscape(): void {
  document.dispatchEvent(new KeyboardEvent('keydown', { key: ESCAPE_KEY }));
}
