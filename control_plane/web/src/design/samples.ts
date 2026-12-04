// The design book's fixed samples: rules as text and the colour tokens theme.css declares, so the book reads no API.

export const BOOK_RULES: readonly string[] = [
  'Near-black ground, one step lighter for cards, one more for raised parts. No pure white, no pure black.',
  'Solid colour only on status pills, priority P0 and labels. Everything else is grey text on grey surfaces.',
  'One accent (violet) for the selected thing, links and the one primary button on a block.',
  'Round tool buttons for choices that keep you on the page (filter, sort). Square buttons for actions that change something.',
  'A status always looks the same: the same pill on the board, in tables, on a record and in the inbox.',
  'Every page is built from these parts only. A new part is added here first; a part with no sample here fails a test.',
  'State lives in the address. Colours come only from the tokens in theme.css, so a colour changes in one place.',
];

// `--color-*: initial` names no colour, so only a declared name with letters and dashes matches.
const COLOUR_TOKEN = /--color-([a-z-]+):/g;

/** The colour tokens theme.css declares, in the order it declares them. */
export function colourTokens(themeText: string): readonly string[] {
  return [...themeText.matchAll(COLOUR_TOKEN)].flatMap((match) => (match[1] === undefined ? [] : [match[1]]));
}
