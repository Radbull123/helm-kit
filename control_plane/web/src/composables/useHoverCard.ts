// When a record link's hover card opens and closes: after a pause on the link, by pointer or by keyboard focus, never by
// touch; kept while the pointer or focus is on the link or the card, gone on Esc; one card in the whole app at a time.
import { computed, onScopeDispose, ref, type ComputedRef } from 'vue';

/** The pause before a card opens, inside the 0.3 to 0.5 s the owner asked for. */
export const OPEN_DELAY_MS = 400;
/** How long a card waits for the pointer to cross the gap from its link onto it. */
export const CLOSE_GRACE_MS = 150;
const TOUCH_POINTER = 'touch';
const ESCAPE_KEY = 'Escape';

type Phase = 'closed' | 'opening' | 'open' | 'closing' | 'dismissed';
type Source = 'link' | 'card' | 'focus';

// The close of the one card open in the app, so a card that opens closes it first.
let closeShown: (() => void) | null = null;

export interface HoverCardState {
  readonly open: ComputedRef<boolean>;
  readonly linkEnter: (pointerType: string) => void;
  readonly linkLeave: () => void;
  readonly cardEnter: () => void;
  readonly cardLeave: () => void;
  readonly pointerPress: () => void;
  readonly focusEnter: () => void;
  readonly focusLeave: () => void;
}

/** beforeClose runs while the card is still drawn, so focus inside it can go back to the link first. */
export function useHoverCard(beforeClose: () => void): HoverCardState {
  const phase = ref<Phase>('closed');
  const present = new Set<Source>();
  // True from a pointer press on the link or the card, or while a close returns focus to the link, until the next focus
  // arrives, the link's or card's pointer leave, or the end of that close: that focus is the pointer's, not the keyboard's.
  let pressed = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function stopTimer(): void {
    clearTimeout(timer);
    timer = undefined;
  }
  function release(): void {
    document.removeEventListener('keydown', onKey);
    if (closeShown === closeThis) closeShown = null;
  }
  function close(next: 'closed' | 'dismissed'): void {
    stopTimer();
    pressed = next === 'closed';  // only Esc's focus return is the keyboard's; a close by leaving or by another card is the pointer's
    beforeClose();
    pressed = false;
    release();
    present.delete('card');  // a card closed under the pointer sends no pointerleave, and a closed card cannot hold the pointer
    // Esc keeps the card away only while the pointer or focus is still there to be on the link; else the next arrival opens it.
    phase.value = next === 'dismissed' && present.size > 0 ? 'dismissed' : 'closed';
  }
  function closeThis(): void {
    close('closed');
  }
  function onKey(event: KeyboardEvent): void {
    if (event.key === ESCAPE_KEY) close('dismissed');
  }
  function show(): void {
    closeShown?.();
    closeShown = closeThis;
    document.addEventListener('keydown', onKey);
    phase.value = 'open';
  }
  function arrive(source: Source): void {
    present.add(source);
    if (phase.value === 'closed') {
      phase.value = 'opening';
      timer = setTimeout(show, OPEN_DELAY_MS);
    } else if (phase.value === 'closing') {
      stopTimer();
      phase.value = 'open';
    }
  }
  function leave(source: Source): void {
    present.delete(source);
    if (present.size > 0) return;
    if (phase.value === 'open') {
      phase.value = 'closing';
      timer = setTimeout(closeThis, CLOSE_GRACE_MS);
    } else if (phase.value === 'opening' || phase.value === 'dismissed') {
      stopTimer();
      phase.value = 'closed';
    }
  }
  onScopeDispose(() => {
    stopTimer();
    release();
  });
  return {
    open: computed(() => phase.value === 'open' || phase.value === 'closing'),
    linkEnter: (pointerType) => {
      if (pointerType !== TOUCH_POINTER) arrive('link');
    },
    linkLeave: () => {
      pressed = false;
      leave('link');
    },
    cardEnter: () => arrive('card'),
    cardLeave: () => {
      pressed = false;
      leave('card');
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
