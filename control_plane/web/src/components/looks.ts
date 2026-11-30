// Class strings and variant names that several parts share; each class string is whole, so Tailwind's scanner finds it.

/** The focus ring every focusable part shows when reached by keyboard. */
export const FOCUS_LOOK = 'focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-1';
/** The ring's 4 px corner, only for parts with no radius of their own: in the old sheet a part's own radius won. */
export const SQUARE_FOCUS_LOOK = 'focus-visible:rounded';
/** Monospace text, and ids in tables and on cards. */
export const MONO_LOOK = 'font-mono text-[12px]';
/** The round text field of the top bar and of a list's words filter. */
export const FIELD_LOOK = 'w-[min(300px,34vw)] rounded-full border border-line bg-card px-3 py-[5px] text-[13px] text-ink';
/** The page's width and side padding, shared by the page and the frame's problem note. */
export const PAGE_WIDTH_LOOK = 'mx-auto max-w-[1500px] px-5 max-wide:px-4';

/** A row of small parts under a heading: a record's meta lines, a card's chips and foot. */
export const ROW_LOOK = 'flex flex-wrap items-center gap-2 text-[13px] text-muted';

export type LabelHue = 'plain' | 'purple' | 'green' | 'blue' | 'red';
export type BtnLook = 'quiet';
/** A button's shape without its display (for a link that is hidden at some widths), and its look (BTN_BASE adds an inline block); a link takes them too, to look like a quiet button. */
export const BTN_SHAPE = 'cursor-pointer whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-[13px] leading-[1.4] no-underline '
  + 'hover:no-underline aria-disabled:pointer-events-none aria-disabled:opacity-35';
export const BTN_BASE = `inline-block ${BTN_SHAPE}`;
export const BTN_LOOKS: Readonly<Record<BtnLook, string>> = {
  quiet: 'border-transparent bg-transparent font-medium text-muted hover:bg-hover',
};
/** The id, number and title cells callers put in a DataTable. */
export const CELL_LOOKS = { id: 'whitespace-nowrap', num: 'whitespace-nowrap text-muted', title: 'text-strong' } as const;
/** The bordered card a question's answer sits in on its record. */
export const BOX_LOOK = 'mt-3 rounded-xl border border-line bg-card';
/** A count beside a heading. */
export const HEADING_COUNT_LOOK = 'ml-1.5 font-normal text-muted';
/** A record's section heading (`.sec h3`). */
export const SECTION_HEADING_LOOK = 'mt-5 mb-[5px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint';
