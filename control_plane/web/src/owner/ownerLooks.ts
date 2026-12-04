// The owner screens' own looks, in the design book's colours: the primary button, the field a code is typed in, the owner host's link.
import { BTN_BASE, BTN_LOOKS, FOCUS_LOOK, SQUARE_FOCUS_LOOK } from '../components/looks';

export const PRIMARY_BUTTON_LOOK = `${BTN_BASE} border-accent-solid bg-accent-solid font-semibold text-on-solid disabled:opacity-35 ${FOCUS_LOOK}`;
export const CODE_FIELD_LOOK = `ml-1.5 rounded-full border border-line bg-card px-3 py-[5px] font-mono text-[13px] text-ink ${FOCUS_LOOK}`;
/** A link to the owner host: another origin, so a plain anchor in TextLink's look rather than a router link. */
export const OWNER_LINK_LOOK = `text-link no-underline hover:underline ${SQUARE_FOCUS_LOOK} ${FOCUS_LOOK}`;
/** A quiet button: Lock, Back. */
export const QUIET_BUTTON_LOOK = `${BTN_BASE} ${BTN_LOOKS.quiet} ${FOCUS_LOOK}`;

/** The owner's own words: a full-width box, as the pages' textarea was. */
export const WORDS_BOX_LOOK = `mt-1.5 block min-h-24 w-full rounded-[10px] border border-line bg-card px-3 py-2 text-[13.5px] text-ink ${FOCUS_LOOK}`;
