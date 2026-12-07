// When a record link's hover card opens: after a pause on the link, by pointer or by keyboard focus, never by touch.
// It reads nothing; the card it opens is the reader's.
import { computed, onScopeDispose, ref, type ComputedRef } from 'vue';

/** The pause before a card opens, inside the 0.3 to 0.5 s the owner asked for. */
export const OPEN_DELAY_MS = 400;
const TOUCH_POINTER = 'touch';

type Phase = 'closed' | 'opening' | 'open';
type Source = 'link' | 'focus';

export interface HoverCardState {
  readonly open: ComputedRef<boolean>;
  readonly linkEnter: (pointerType: string) => void;
  readonly linkLeave: () => void;
  readonly pointerPress: () => void;
  readonly focusEnter: () => void;
  readonly focusLeave: () => void;
}

export function useHoverCard(): HoverCardState {
  const phase = ref<Phase>('closed');
  const present = new Set<Source>();
  let pressed = false;  // a pointer press focuses the link, and that focus is the pointer's, not the keyboard's
  let timer: ReturnType<typeof setTimeout> | undefined;

  function stopTimer(): void {
    clearTimeout(timer);
    timer = undefined;
  }
  function arrive(source: Source): void {
    present.add(source);
    if (phase.value !== 'closed') return;
    phase.value = 'opening';
    timer = setTimeout(() => { phase.value = 'open'; }, OPEN_DELAY_MS);
  }
  function leave(source: Source): void {
    present.delete(source);
    if (present.size > 0) return;
    stopTimer();
    phase.value = 'closed';
  }
  onScopeDispose(stopTimer);
  return {
    open: computed(() => phase.value === 'open'),
    linkEnter: (pointerType) => {
      if (pointerType !== TOUCH_POINTER) arrive('link');
    },
    linkLeave: () => {
      pressed = false;
      leave('link');
    },
    pointerPress: () => {
      pressed = true;
    },
    focusEnter: () => {
      if (pressed) pressed = false;
      else arrive('focus');
    },
    focusLeave: () => leave('focus'),
  };
}
