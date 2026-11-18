// What a record's facts and reply say beyond their rows: its priority badge, its labels, the rail's rows (the priority rides in the
// badge), the answer's line, and the PR and held-answer sections.
import type { components } from '../api/types.gen';
import { isIdToken, isPrToken, type Token } from '../api/tokens';
import type { LabelHue } from '../components/looks';

type Fact = components['schemas']['Fact'];
type Answer = components['schemas']['Answer'];
type WaitingItem = components['schemas']['WaitingItem'];
/** A name and the record text under it: a section's heading and body, or a rail fact's name and value. */
export interface TokenSection { readonly name: string; readonly tokens: readonly Token[] }
export interface RecordLabel { readonly text: string; readonly hue: LabelHue }

const PRIORITY_FACT = 'Priority';
const BLOCKS_FACT = 'Blocks work';
const TAGS_FACT = 'Tags';
const BLOCKS_WORK = 'true';
const TAG_SEPARATOR = ',';
const BLOCKS_LABEL: RecordLabel = { text: 'blocks', hue: 'red' };
const PRS_SECTION = 'PRs';
const PART_SEPARATOR: Token = { text: ' · ' };
const PR_SEPARATOR: Token = { text: ' ' };

/** A fact's words as written: its ids and PRs left out, as the labels read them. */
function plainText(tokens: readonly Token[]): string {
  return tokens.map((token) => (isIdToken(token) || isPrToken(token) ? '' : token.text)).join('');
}

function factText(facts: readonly Fact[], label: string): string {
  const fact = facts.find((candidate) => candidate.label === label);
  return fact ? plainText(fact.tokens) : '';
}

export function priorityOf(facts: readonly Fact[]): string | null {
  return factText(facts, PRIORITY_FACT) || null;
}

export function recordLabels(facts: readonly Fact[]): readonly RecordLabel[] {
  const tags = factText(facts, TAGS_FACT).split(TAG_SEPARATOR).map((tag) => tag.trim()).filter((tag) => tag !== '');
  return [...(factText(facts, BLOCKS_FACT) === BLOCKS_WORK ? [BLOCKS_LABEL] : []), ...tags.map((tag): RecordLabel => ({ text: tag, hue: 'plain' }))];
}

export function railFacts(facts: readonly Fact[]): readonly TokenSection[] {
  return facts.filter((fact) => fact.label !== PRIORITY_FACT).map((fact) => ({ name: fact.label, tokens: fact.tokens }));
}

/** The decision, what it replaces, who and when, each given part once, set apart by a dot. */
export function answerLine(answer: Answer): readonly Token[] {
  const parts: readonly (readonly Token[])[] = [answer.decision, answer.replaced ? [{ text: 'replaces ' }, ...answer.replaced] : [],
    answer.by ? [{ text: answer.by }] : [], answer.at ? [{ text: answer.at }] : []];
  return parts.filter((part) => part.length > 0).flatMap((part, position) => (position === 0 ? [...part] : [PART_SEPARATOR, ...part]));
}

export function prSections(prs: readonly number[]): readonly TokenSection[] {
  const tokens = prs.flatMap((pr, position): Token[] => (position === 0 ? [{ pr }] : [PR_SEPARATOR, { pr }]));
  return tokens.length === 0 ? [] : [{ name: PRS_SECTION, tokens }];
}

export function heldSections(reply: WaitingItem | undefined): readonly TokenSection[] {
  return reply?.held_decision ? [{ name: `Held answer ${reply.held_decision}`, tokens: [{ text: reply.held_statement ?? '' }] }] : [];
}
