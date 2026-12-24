// Class strings and variant names that several parts share; each class string is whole, so Tailwind's scanner finds it.
// The design book reads the variant names from the same maps, so a look added here is drawn there with no edit to the book.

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
export type BtnLook = 'quiet' | 'plain';
/** A status pill's look per status; a status no key names takes PILL_DEFAULT_LOOK. */
export const PILL_DEFAULT_LOOK = 'bg-raised text-ink';
export const PILL_LOOKS: Readonly<Record<string, string>> = {
  pending: 'bg-raised text-ink before:border-dashed',
  open: 'bg-raised text-ink before:border-dashed',
  in_progress: 'bg-s-blue text-on-solid',
  blocked: 'bg-s-red text-on-solid',
  failed: 'bg-s-red text-on-solid',
  fail: 'bg-s-red text-on-solid',
  done: 'bg-t-green text-s-green before:bg-current',
  active: 'bg-t-green text-s-green before:bg-current',
  approved: 'bg-t-green text-s-green before:bg-current',
  answered: 'bg-t-green text-s-green before:bg-current',
  pass: 'bg-t-green text-s-green',
  succeeded: 'bg-t-green text-s-green',
  closed: 'bg-t-green text-s-green',
  'pending-review': 'bg-s-purple text-on-solid',
  partial: 'bg-t-amber text-s-amber',
  requested: 'bg-t-amber text-s-amber',
  'waiting for you': 'bg-t-amber text-s-amber',
  'waits for you': 'bg-t-amber text-s-amber before:bg-current',
  'waits for the agent': 'bg-t-blue text-ink',
  superseded: 'bg-raised text-faint line-through',
  revoked: 'bg-raised text-faint line-through',
  retired: 'bg-raised text-faint line-through',
};
/** The priority badge's look: P0 to P2 by key; any other priority, or none, takes PRI_DEFAULT_LOOK. */
export const PRI_DEFAULT_LOOK = 'bg-raised text-muted';
export const PRI_LOOKS: Readonly<Record<string, string>> = {
  P0: 'bg-s-red text-on-solid',
  P1: 'bg-t-red text-s-red',
  P2: 'bg-t-amber text-s-amber',
};
/** A label's look per hue. */
export const LABEL_LOOKS: Readonly<Record<LabelHue, string>> = {
  plain: 'bg-raised text-muted',
  purple: 'bg-s-purple text-on-solid',
  green: 'bg-s-green text-on-solid',
  blue: 'bg-s-blue text-on-solid',
  red: 'bg-s-red text-on-solid',
};
/** A task's severity chip hue per severity; any other severity is drawn plain. */
export const SEVERITY_HUES: Readonly<Record<'critical' | 'major' | 'minor' | 'trivial', LabelHue>> = { critical: 'red', major: 'purple', minor: 'blue', trivial: 'green' };
/** A button's shape without its display (for a link that is hidden at some widths), and its look (BTN_BASE adds an inline block); a link takes them too, to look like a quiet button. */
export const BTN_SHAPE = 'cursor-pointer whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-[13px] leading-[1.4] no-underline '
  + 'hover:no-underline aria-disabled:pointer-events-none aria-disabled:opacity-35';
export const BTN_BASE = `inline-block ${BTN_SHAPE}`;
export const BTN_LOOKS: Readonly<Record<BtnLook, string>> = {
  quiet: 'border-transparent bg-transparent font-medium text-muted hover:bg-hover',
  plain: 'border-line bg-raised font-semibold text-ink hover:border-faint',
};
/** The id, number and title cells callers put in a DataTable. */
export const CELL_LOOKS = { id: 'whitespace-nowrap', num: 'whitespace-nowrap text-muted', title: 'text-strong' } as const;
/** The bordered card a question's answer sits in on its record. */
export const BOX_LOOK = 'mt-3 rounded-xl border border-line bg-card';
/** A count beside a heading. */
export const HEADING_COUNT_LOOK = 'ml-1.5 font-normal text-muted';
// Facts whose names are long sentences: in a narrow window each name stands over its value, which the name would otherwise squeeze.
export const STACKED_WHEN_NARROW_LOOK = 'max-wide:grid-cols-1 max-wide:gap-y-0.5 max-wide:[&>dt~dt]:mt-2';
/** A record's section heading (`.sec h3`). */
export const SECTION_HEADING_LOOK = 'mt-5 mb-[5px] text-[11px] font-semibold uppercase tracking-[.06em] text-faint';

/** A card: kind and id, title, context, chips and foot, one line each (`.card`); cards side by side, as many as fit (`.cards`). */
export const CARD_LOOK = 'flex flex-col gap-[9px] rounded-xl border border-line bg-card px-4 py-3.5';
export const CARDS_LOOK = 'grid grid-cols-[repeat(auto-fill,minmax(290px,1fr))] gap-3.5';
/** A card's title line (`.card .ct`). */
export const CARD_TITLE_LOOK = 'text-[15px] font-semibold leading-[1.35] text-strong';
/** A card's text: its title and description as one block between the id line and the rows under it. */
export const CARD_BODY_LOOK = 'flex min-h-0 flex-col gap-[9px]';
/** The block as a scroll region: it scrolls on its own, not the page behind it, and shows a ring when keyboard focus reaches it. */
export const CARD_BODY_SCROLL_LOOK = `overflow-y-auto overscroll-contain ${FOCUS_LOOK}`;
/** A hover card's frame: 360 px wide at most, never wider than the window; 24 rem tall at most, with a shadow over the page. */
export const HOVER_CARD_LOOK = 'flex max-h-96 min-h-0 w-[360px] max-w-[calc(100vw-16px)] flex-col rounded-xl shadow-lg';
/** The body's own text look (index.html), so a card opened from a nowrap cell, an uppercase header or a heading reads as body text. */
export const HOVER_CARD_RESET_LOOK = 'whitespace-normal normal-case tracking-normal font-normal font-sans not-italic text-left text-wrap wrap-break-word text-[14.5px]/[1.5] text-ink';
/** A toolbar chip, and the chip of the choice shown (`.tool`, `.tool.on`), with their counts (`.tool .n`). */
export const TOOL_LOOK = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-line px-3 py-1 text-[13px] text-ink no-underline hover:border-faint hover:no-underline';
export const TOOL_ON_LOOK = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-accent-bg bg-accent-bg px-3 py-1 text-[13px] font-semibold text-accent no-underline hover:no-underline';
export const TOOL_COUNT_LOOK = 'font-normal text-muted';
export const TOOL_ON_COUNT_LOOK = 'opacity-75';
