// Splits a record text into plain text, links to the records the reply says it names and to the acceptance items it says
// another task holds, and PR links; nothing else is linked.
import type { AcceptanceRef, NamedIds, RecordRef } from '../api/resources';

export type TextPart =
  | { readonly kind: 'text'; readonly text: string }
  | { readonly kind: 'record'; readonly text: string; readonly ref: RecordRef }
  | { readonly kind: 'acceptance'; readonly text: string; readonly ref: AcceptanceRef }
  | { readonly kind: 'pr'; readonly text: string; readonly href: string };

export interface PrLinking {
  readonly prUrlBase: string | null;
  readonly prRepoName: string;
}
/** No PR links: a text shown before the settings say how PRs link, and the list cells and cards, which drew them as text. */
export const NO_PR_LINKS: PrLinking = { prUrlBase: null, prRepoName: '' };

// Python's Unicode `\w` and `\b`: JavaScript's know only ASCII letters, so an id or #N after a Cyrillic letter would link.
const WORD_CHARACTER = '\\p{L}\\p{N}_';
const NOT_AFTER_WORD = `(?<![${WORD_CHARACTER}])`;
const NOT_BEFORE_WORD = `(?![${WORD_CHARACTER}])`;
// A `#N` after `&` is an HTML character reference, not a PR.
const NOT_AFTER_WORD_OR_AMPERSAND = `(?<![${WORD_CHARACTER}&])`;

function escaped(written: string): string {
  return written.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// The id and PR pattern the Vue screens link with, with the ids the reply names, records and acceptance items alike, in place of a pattern of every id's shape.
function tokenPattern(named: NamedIds, linking: PrLinking): RegExp | null {
  const alternatives: string[] = [];
  const ids = [...named.mentions, ...named.acceptance_mentions].map((ref) => ref.id);
  if (ids.length > 0) {
    const longestFirst = ids.sort((first, second) => second.length - first.length).map(escaped);
    alternatives.push(`(?<id>${NOT_AFTER_WORD}(?:${longestFirst.join('|')})${NOT_BEFORE_WORD})`);
  }
  if (linking.prUrlBase !== null) {
    alternatives.push(`(?:(?<=${escaped(linking.prRepoName)})|${NOT_AFTER_WORD_OR_AMPERSAND})#(?<pr>\\d+)${NOT_BEFORE_WORD}`);
  }
  return alternatives.length === 0 ? null : new RegExp(alternatives.join('|'), 'gu');
}

function addText(parts: TextPart[], written: string): void {
  if (written === '') return;
  const last = parts.at(-1);
  if (last?.kind === 'text') parts[parts.length - 1] = { kind: 'text', text: last.text + written };
  else parts.push({ kind: 'text', text: written });
}

export function partsOf(written: string, named: NamedIds, linking: PrLinking): readonly TextPart[] {
  const parts: TextPart[] = [];
  const pattern = tokenPattern(named, linking);
  if (pattern === null) {
    addText(parts, written);
    return parts;
  }
  const records = new Map(named.mentions.map((ref) => [ref.id, ref]));
  const items = new Map(named.acceptance_mentions.map((ref) => [ref.id, ref]));
  let position = 0;
  for (const found of written.matchAll(pattern)) {
    addText(parts, written.slice(position, found.index));
    const id = found.groups?.id;
    const record = id === undefined ? undefined : records.get(id);
    const item = id === undefined ? undefined : items.get(id);
    if (record !== undefined) parts.push({ kind: 'record', text: found[0], ref: record });
    else if (item !== undefined) parts.push({ kind: 'acceptance', text: found[0], ref: item });
    else parts.push({ kind: 'pr', text: found[0], href: `${linking.prUrlBase}${found.groups?.pr}` });
    position = found.index + found[0].length;
  }
  addText(parts, written.slice(position));
  return parts;
}
