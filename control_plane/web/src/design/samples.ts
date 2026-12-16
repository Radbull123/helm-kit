// The design book's fixed samples: rules as text and the colour tokens theme.css declares, so the book reads no API.

import type { ApiProblem } from '../api/client';
import type { NamedIds, RecordReply } from '../api/resources';
import type { CardModel } from '../cards/cardOf';
import type { Glance } from '../cards/glanceOf';
import type { NavItem } from '../frame';
import type { ListCellKind } from '../lists/listColumns';
import type { OwnerLineProps, OwnerLineState } from '../owner/ownerLine';
import { loginRefusalSentence } from '../owner/ownerSentences';
import type { CardTarget } from '../paths';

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

/** A look map's variant names, typed by its key; Object.keys alone gives string[]. */
export function lookNames<Look extends string>(looks: Readonly<Record<Look, string>>): readonly Look[] {
  return Object.keys(looks) as Look[];
}

/** A status no look names, so the pill's fallback look is drawn; an empty status takes the same look. */
export const UNLISTED_STATUS = 'queued';
/** Two priorities no look names: one with its text, and none, drawn as a dash; both take the fallback look. */
export const UNLISTED_PRIORITIES: readonly (string | null)[] = ['P3', null];

/** A sample card whose text names no id. */
const NAMES_NOTHING: NamedIds = { mentions: [], acceptance_mentions: [] };

/** One card per kind, written out whole rather than built by cardOf, so the book shows the card's look and vue-tsc checks each field. */
export const SAMPLE_CARDS: readonly CardModel[] = [
  { kind: 'Task', id: 'TASK-001', target: { kind: 'task', id: 'TASK-001' }, priority: 'P2', title: 'Scheduled CSV export for saved reports', named: NAMES_NOTHING,
    context: 'In iteration one', chips: [{ kind: 'pill', text: 'in_progress' }, { kind: 'label', text: 'design', hue: 'purple' }, { kind: 'label', text: 'feature', hue: 'green' }],
    foot: 'Created 2026-01-10 · 5 decisions' },
  { kind: 'Question', id: 'Q-team-0001', target: { kind: 'question', id: 'Q-team-0001' }, priority: 'P1', title: 'Retry a failed export of TASK-001 once, or alert the creator straight away?',
    named: { mentions: [{ kind: 'task', id: 'TASK-001' }], acceptance_mentions: [] }, context: 'team → architecture',
    chips: [{ kind: 'pill', text: 'open' }, { kind: 'label', text: 'blocks', hue: 'red' }, { kind: 'label', text: 'owner-only', hue: 'plain' }], foot: 'Asked 2026-01-10 · task TASK-001' },
  { kind: 'Decision', id: 'D-T-0001', target: { kind: 'decision', id: 'D-T-0001' }, priority: null, title: 'A failed export is retried once, then its creator is emailed', named: NAMES_NOTHING,
    context: 'Decided by a team lead', chips: [{ kind: 'pill', text: 'active' }, { kind: 'label', text: 'product', hue: 'blue' }], foot: 'Recorded 2026-01-10 · 1 task' },
  { kind: 'Escalation', id: 'E-0001', target: { kind: 'escalation', id: 'E-0001' }, priority: null, title: 'Does a download link need a sign-in?', named: NAMES_NOTHING,
    context: 'On Q-team-0002 · security zone', chips: [{ kind: 'pill', text: 'closed' }, { kind: 'label', text: 'security', hue: 'red' }], foot: 'Opened 2026-01-09 · 1 question' },
  { kind: 'Evidence', id: 'EV-team-0001', target: { kind: 'evidence', id: 'EV-team-0001' }, priority: null, title: 'AC-1', named: NAMES_NOTHING,
    context: 'For TASK-001 · checked by the build lead', chips: [{ kind: 'pill', text: 'pass' }, { kind: 'label', text: 'pkg-sample', hue: 'plain' }], foot: 'Checked 2026-01-09 · 1 task' },
  { kind: 'Action', id: 'A-team-0001', target: { kind: 'action', id: 'A-team-0001' }, priority: null, title: 'deploy: the export worker to staging', named: NAMES_NOTHING,
    context: 'Outcome of A-team-0002', chips: [{ kind: 'pill', text: 'succeeded' }, { kind: 'label', text: 'install', hue: 'plain' }], foot: 'Done 2026-01-09' },
];

/** A top bar with every NavLink look: the current one, and not current. */
export const SAMPLE_NAV: readonly NavItem[] = [
  { key: 'board:team', to: '/modules/team/board', label: 'Team board' },
  { key: 'questions', to: '/questions', label: 'Questions' },
  { key: 'decisions', to: '/decisions', label: 'Decisions' },
  { key: 'waiting', to: '/waiting', label: 'Waiting for you', count: 3 },
  { key: 'design', to: '/design', label: 'Design book' },
];
export const SAMPLE_NAV_CURRENT = 'design';

export interface SampleTool {
  readonly text: string;
  readonly to: string;
  readonly active: boolean;
  readonly count: number | undefined;
}
export interface SampleToolRow {
  readonly label: string;
  readonly tools: readonly SampleTool[];
}
/** Tool chips on and off, with and without a count. */
export const SAMPLE_TOOL_ROWS: readonly SampleToolRow[] = [
  { label: 'Status', tools: [
    { text: 'all', to: '/questions', active: true, count: 716 },
    { text: 'waiting for approval', to: '/questions?status=open', active: false, count: 58 },
    { text: 'answered', to: '/questions?status=answered', active: false, count: undefined },
  ] },
  { label: 'Sort', tools: [
    { text: 'newest', to: '/questions?sort=-created', active: true, count: undefined },
    { text: 'oldest', to: '/questions?sort=created', active: false, count: undefined },
  ] },
];

export const SAMPLE_EXTERNAL_LINK = 'https://example.com/team/app/pull/1';

/** A question and a decision written out whole, which between them fill every cell kind of a list. */
export const SAMPLE_ROWS: readonly RecordReply[] = [
  { id: 'Q-team-0001', kind: 'question', module: 'team', title: 'Does a download link need a sign-in?', statement: null, status: 'open',
    recorded_at: '2026-01-10T09:00:00Z', created_at: '2026-01-10T09:00:00Z', created_source: 'recorded_at', settled_by: null,
    fields: { priority: 'P0', blocking: 'true', feature: 'TASK-001', tags: ['owner-only'] }, sections: [], answer: null, related: [],
    mentions: [{ kind: 'task', id: 'TASK-001' }], acceptance_mentions: [], prs: [], checklist: null, brief: null },
  { id: 'D-T-0001', kind: 'decision', module: 'team', title: 'A failed export is retried once, then its creator is emailed',
    statement: 'A failed export is retried once; if it fails again, its creator is emailed.', status: 'active',
    recorded_at: '2026-01-10T10:00:00Z', created_at: '2026-01-10T10:00:00Z', created_source: 'recorded_at', settled_by: null,
    fields: { decided_by: 'human:product', question: 'Q-team-0001' }, sections: [], answer: null, related: [],
    mentions: [{ kind: 'question', id: 'Q-team-0001' }], acceptance_mentions: [], prs: [], checklist: null, brief: null },
];

/** One heading per cell kind; a kind added to ListCellKind stops vue-tsc until it is named here. */
export const CELL_HEADINGS: Readonly<Record<ListCellKind, string>> = {
  priority: 'Pri', id: 'Id', title: 'Title', state: 'Status', blocks: 'Blocks', labels: 'Tags', module: 'Module',
  task: 'Task', question: 'Question', by: 'By', kind: 'Kind', created: 'Created',
};

export interface SampleSection {
  readonly name: string;
  readonly text: string;
}
export const SAMPLE_SECTIONS: readonly SampleSection[] = [
  { name: 'Question', text: 'Should the first release include the sorting controls?' },
  { name: 'Options', text: 'A: yes, in the first release. B: no, in the second.' },
];

export type SampleFact =
  | { readonly name: string; readonly look: 'pill' | 'text'; readonly value: string }
  | { readonly name: string; readonly look: 'link'; readonly value: string; readonly to: string };
export const SAMPLE_FACTS: readonly SampleFact[] = [
  { name: 'Status', look: 'pill', value: 'open' },
  { name: 'Module', look: 'text', value: 'team' },
  { name: 'Task', look: 'link', value: 'TASK-001', to: '/tasks/TASK-001' },
];

/** One problem of each kind a screen's read can end in. */
export const SAMPLE_PROBLEMS: { readonly [Kind in ApiProblem['kind']]: Extract<ApiProblem, { kind: Kind }> } = {
  'not-found': { kind: 'not-found' },
  refused: { kind: 'refused', status: 403 },
  'server-down': { kind: 'server-down' },
};

const SAMPLE_OWNER_ORIGIN = 'http://helm-cp.localhost:18800';
const SAMPLE_UNLOCK_ADDRESS = `${SAMPLE_OWNER_ORIGIN}/unlock`;
/** The owner access line in each of its four states; a state added to OwnerLineState stops vue-tsc until it has a sample. */
export const SAMPLE_OWNER_LINES: Readonly<Record<OwnerLineState, OwnerLineProps>> = {
  'writes-off': { access: { writes: 'off', env_file: '~/project/.env' }, onOwnerHost: true, unlockAddress: SAMPLE_UNLOCK_ADDRESS, locking: false },
  'off-owner-host': { access: { writes: 'on', env_file: null }, onOwnerHost: false, unlockAddress: SAMPLE_UNLOCK_ADDRESS, locking: false },
  'no-login': { access: { writes: 'on', env_file: null }, session: { state: 'locked', ends_at: null }, onOwnerHost: true,
    unlockAddress: SAMPLE_UNLOCK_ADDRESS, locking: false },
  unlocked: { access: { writes: 'on', env_file: null }, session: { state: 'unlocked', ends_at: '2026-01-10T18:00:00Z' }, onOwnerHost: true,
    unlockAddress: SAMPLE_UNLOCK_ADDRESS, locking: false },
};
/** The sentence the app shows when Lock is refused for a stale csrf token, made by the app's own function. */
export const SAMPLE_LOCK_REFUSAL = loginRefusalSentence({ kind: 'refused', status: 403, reason: 'csrf' }, SAMPLE_OWNER_ORIGIN);

const SAMPLE_TASK_TARGET: CardTarget = { kind: 'task', id: 'TASK-001' };
const SAMPLE_ITEM_TARGET: CardTarget = { kind: 'acceptance', id: 'AC-TEAM-001', task: 'TASK-001' };
const SAMPLE_ITEM_TEXT = 'A saved report can be exported as CSV on a schedule its owner picks, daily or weekly at a set hour, and each '
  + 'export lands in the team folder under the report name and the day it ran.';
/** The id the book's RecordLink sample points at; the book provides no reader, so it stays a plain link. */
export const SAMPLE_LINK_TARGET: CardTarget = SAMPLE_TASK_TARGET;
const SAMPLE_LONG_TARGET: CardTarget = { kind: 'task', id: 'TASK-002' };
const LONG_SAMPLE_REPEATS = 5;
/** A description longer than a card holds, so the book shows the bound and the scroll. */
const SAMPLE_LONG_TEXT = `${SAMPLE_ITEM_TEXT} `.repeat(LONG_SAMPLE_REPEATS).trim();
/** The hover card in each state it can show, written out whole so vue-tsc checks every field. */
export const SAMPLE_GLANCES: readonly Glance[] = [
  { state: 'found', target: SAMPLE_TASK_TARGET, card: { kind: 'Task', id: 'TASK-001', target: SAMPLE_TASK_TARGET, priority: null,
    title: 'Scheduled CSV export for saved reports', named: NAMES_NOTHING, context: '', chips: [], foot: '',
    description: `AC-TEAM-001: ${SAMPLE_ITEM_TEXT}` } },
  { state: 'found', target: SAMPLE_ITEM_TARGET, card: { kind: 'Acceptance item', id: 'AC-TEAM-001', target: SAMPLE_ITEM_TARGET,
    priority: null, title: 'In TASK-001 · Scheduled CSV export for saved reports',
    named: { mentions: [{ kind: 'task', id: 'TASK-001' }], acceptance_mentions: [] }, context: '', chips: [], foot: '',
    description: SAMPLE_ITEM_TEXT } },
  { state: 'reading', target: { kind: 'decision', id: 'D-T-0001' } },
  { state: 'missing', target: { kind: 'question', id: 'Q-team-0009' } },
  { state: 'problem', target: { kind: 'decision', id: 'D-T-0001' }, problem: { kind: 'server-down' } },
  { state: 'found', target: SAMPLE_LONG_TARGET, card: { kind: 'Task', id: 'TASK-002', target: SAMPLE_LONG_TARGET, priority: null,
    title: 'Scheduled CSV export for saved reports', named: NAMES_NOTHING, context: '', chips: [], foot: '',
    description: SAMPLE_LONG_TEXT } },
];
