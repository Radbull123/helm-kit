// Class strings and variant names that several parts share; each class string is whole, so Tailwind's scanner finds it.

/** The old global :focus-visible ring (`:focus-visible` in stylesheet.py), on every focusable part. */
export const FOCUS_LOOK = 'focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-1';
/** The ring's 4 px corner, only for parts with no radius of their own: in the old sheet a part's own radius won. */
export const SQUARE_FOCUS_LOOK = 'focus-visible:rounded';
/** .mono (stylesheet.py), and ids in tables and on cards (`td.id a`, `.kid a`). */
export const MONO_LOOK = 'font-mono text-[12px]';
/** .field (stylesheet.py): the round text field of the top bar and of a list's words filter. */
export const FIELD_LOOK = 'w-[min(300px,34vw)] rounded-full border border-line bg-card px-3 py-[5px] text-[13px] text-ink';
/** The page's width and side padding (`.page` in stylesheet.py), shared by the page and the frame's problem note. */
export const PAGE_WIDTH_LOOK = 'mx-auto max-w-[1500px] px-5 max-wide:px-4';
/** .cards (stylesheet.py): the grid every list of cards sits in. */
export const CARDS_LOOK = 'grid grid-cols-[repeat(auto-fill,minmax(290px,1fr))] gap-3.5';

/** A row of small parts under a heading: a record's meta lines, a card's chips and foot. */
export const ROW_LOOK = 'flex flex-wrap items-center gap-2 text-[13px] text-muted';

export type LabelHue = 'plain' | 'purple' | 'green' | 'blue' | 'red';
export type BtnLook = 'plain' | 'primary' | 'quiet';
/** .btn (stylesheet.py): a button's shape, and its three looks; a link takes them too, to look like a quiet button. */
export const BTN_BASE = 'inline-block cursor-pointer whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-[13px] leading-[1.4] no-underline '
  + 'hover:no-underline aria-disabled:pointer-events-none aria-disabled:opacity-35';
export const BTN_LOOKS: Readonly<Record<BtnLook, string>> = {
  plain: 'border-line bg-raised font-semibold text-ink hover:border-faint',
  primary: 'border-accent-solid bg-accent-solid font-semibold text-on-solid',
  quiet: 'border-transparent bg-transparent font-medium text-muted hover:bg-hover',
};
export type SortDirection = 'asc' | 'desc';
/** td.id, td.num, td.title (stylesheet.py), for the cells callers put in a DataTable. */
export const CELL_LOOKS = { id: 'whitespace-nowrap', num: 'whitespace-nowrap text-muted', title: 'text-strong' } as const;
/** .box (stylesheet.py): the bordered card that both the recommendation box and the owner's own box are. */
export const BOX_LOOK = 'mt-3 rounded-xl border border-line bg-card';
/** The owner's words box (`.box.own textarea` in stylesheet.py); its own focus look outranked the global ring there, and still does. */
export const WORDS_FIELD_LOOK = 'block min-h-[104px] w-full resize-y rounded-lg border border-line bg-bg px-[11px] py-[9px] text-strong '
  + 'focus:border-transparent focus:outline-2 focus:-outline-offset-1 focus:outline-accent';
/** .page h1 .n, .record h2 .n (stylesheet.py): a count beside a heading. */
export const HEADING_COUNT_LOOK = 'ml-1.5 font-normal text-muted';
/** A board column's card count; the Python board's `.col` rules are gone. */
export const COLUMN_COUNT_LOOK = 'text-[14px] text-muted';
/** A record's section heading (`.sec h3`); the record's "From" heading shares it. */
export const SECTION_HEADING_LOOK = 'mt-5 mb-[5px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint';
