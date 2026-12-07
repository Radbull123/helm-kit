// Splits a record text into plain text, links to the records the reply says it names, and PR links; nothing else is linked.
import type { RecordRef } from '../api/resources';

export type TextPart =
  | { readonly kind: 'text'; readonly text: string }
  | { readonly kind: 'record'; readonly text: string; readonly ref: RecordRef }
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

// The id and PR pattern main's pages linked with, with the ids the reply's mentions name in place of a pattern of every id's shape.
function tokenPattern(mentions: readonly RecordRef[], linking: PrLinking): RegExp | null {
  const alternatives: string[] = [];
  if (mentions.length > 0) {
    const ids = mentions.map((ref) => ref.id).sort((first, second) => second.length - first.length).map(escaped);
    alternatives.push(`(?<id>${NOT_AFTER_WORD}(?:${ids.join('|')})${NOT_BEFORE_WORD})`);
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

export function partsOf(written: string, mentions: readonly RecordRef[], linking: PrLinking): readonly TextPart[] {
  const parts: TextPart[] = [];
  const pattern = tokenPattern(mentions, linking);
  if (pattern === null) {
    addText(parts, written);
    return parts;
  }
  const byId = new Map(mentions.map((ref) => [ref.id, ref]));
  let position = 0;
  for (const found of written.matchAll(pattern)) {
    addText(parts, written.slice(position, found.index));
    const ref = found.groups?.id === undefined ? undefined : byId.get(found.groups.id);
    if (ref !== undefined) parts.push({ kind: 'record', text: found[0], ref });
    else parts.push({ kind: 'pr', text: found[0], href: `${linking.prUrlBase}${found.groups?.pr}` });
    position = found.index + found[0].length;
  }
  addText(parts, written.slice(position));
  return parts;
}
