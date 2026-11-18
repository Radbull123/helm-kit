// Class strings and variant names that several parts share; each class string is whole, so Tailwind's scanner finds it.

/** The old global :focus-visible ring (stylesheet.py:17), on every focusable part. */
export const FOCUS_LOOK = 'focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-1';
/** The ring's 4 px corner, only for parts with no radius of their own: in the old sheet a part's own radius won. */
export const SQUARE_FOCUS_LOOK = 'focus-visible:rounded';
/** .mono (stylesheet.py:18), and ids in tables and on cards (136). */
export const MONO_LOOK = 'font-mono text-[12px]';
/** .field (stylesheet.py:28): the round text field of the top bar and of a list's words filter. */
export const FIELD_LOOK = 'w-[min(300px,34vw)] rounded-full border border-line bg-card px-3 py-[5px] text-[13px] text-ink';
/** The page's width and side padding (stylesheet.py:62, 129), shared by the page and the frame's problem note. */
export const PAGE_WIDTH_LOOK = 'mx-auto max-w-[1500px] px-5 max-wide:px-4';
/** .cards (stylesheet.py:69): the grid every list of cards sits in. */
export const CARDS_LOOK = 'grid grid-cols-[repeat(auto-fill,minmax(290px,1fr))] gap-3.5';

export type LabelHue = 'plain' | 'purple' | 'green' | 'blue' | 'red';
export type BtnLook = 'plain' | 'primary' | 'quiet';
export type SortDirection = 'asc' | 'desc';
/** td.id, td.num, td.title (stylesheet.py:80), for the cells callers put in a DataTable. */
export const CELL_LOOKS = { id: 'whitespace-nowrap', num: 'whitespace-nowrap text-muted', title: 'text-strong' } as const;
/** .box (stylesheet.py:91): the bordered card that both the recommendation box and the owner's own box are. */
export const BOX_LOOK = 'mt-3 rounded-xl border border-line bg-card';
/** The owner's words box (stylesheet.py:96-97); its own focus look outranked the global ring there, and still does. */
export const WORDS_FIELD_LOOK = 'block min-h-[104px] w-full resize-y rounded-lg border border-line bg-bg px-[11px] py-[9px] text-strong '
  + 'focus:border-transparent focus:outline-2 focus:-outline-offset-1 focus:outline-accent';
/** .page h1 .n, .record h2 .n (stylesheet.py:63, 65): a count beside a heading. */
export const HEADING_COUNT_LOOK = 'ml-1.5 font-normal text-muted';
/** .col .ch .n (stylesheet.py:72): a board column's card count. */
export const COLUMN_COUNT_LOOK = 'text-[14px] text-muted';
