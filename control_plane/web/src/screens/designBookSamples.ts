// The design book's fixed samples, from design/book.py at 6cb0a52 as the owner's commit anonymised them; nothing here is memory.
import type { ApiError } from '../api/client';
import type { RecordKind, Token } from '../api/tokens';
import type { LabelHue, SortDirection } from '../components/looks';
import type { RecordRef } from '../paths';
import { ANSWER_HINT, NOTHING_WAITING_LINE } from '../ownerSentences';

export const LEAD = 'The parts every page is built from. This page is drawn by the same components as the other pages, so it cannot drift from them.';
export const CARD_LEAD = 'Five lines, always in this order: kind and id (priority at the right when the object has one), title, one context line, status and labels, one foot line.';
export const RULES = [
  'Near-black ground, one step lighter for cards, one more for raised parts. No pure white, no pure black.',
  'Solid colour only on status pills, priority P0 and labels. Everything else is grey text on grey surfaces.',
  'One accent (violet) for the selected thing, links and the one primary button on a block.',
  'Round tool buttons for choices that keep you on the page (filter, sort). Square buttons for actions that change something.',
  'A status always looks the same: the same pill on the board, in tables, on a record and in the inbox.',
  'Every page is built from these parts only. A new part is added here first.',
  'State lives in the URL. Script only fetches and draws. Colours come only from the tokens, which are the Tailwind theme.',
] as const;

export type TokenName = 'bg' | 'card' | 'raised' | 'hover' | 'line' | 'strong' | 'ink' | 'muted' | 'faint'
  | 'accent' | 'accent-bg' | 'accent-solid' | 'on-solid'
  | 's-blue' | 's-purple' | 's-red' | 's-green' | 's-amber' | 't-blue' | 't-purple' | 't-red' | 't-green' | 't-amber';
export const TOKEN_GROUPS: readonly { readonly title: string; readonly names: readonly TokenName[] }[] = [
  { title: 'Ground and surfaces', names: ['bg', 'card', 'raised', 'hover', 'line'] },
  { title: 'Text', names: ['strong', 'ink', 'muted', 'faint'] },
  { title: 'Accent', names: ['accent', 'accent-bg', 'accent-solid', 'on-solid'] },
  { title: 'Status, solid', names: ['s-blue', 's-purple', 's-red', 's-green', 's-amber'] },
  { title: 'Status, tint', names: ['t-blue', 't-purple', 't-red', 't-green', 't-amber'] },
];
export const SWATCH_LOOKS: Readonly<Record<TokenName, string>> = {
  bg: 'bg-bg', card: 'bg-card', raised: 'bg-raised', hover: 'bg-hover', line: 'bg-line',
  strong: 'bg-strong', ink: 'bg-ink', muted: 'bg-muted', faint: 'bg-faint',
  accent: 'bg-accent', 'accent-bg': 'bg-accent-bg', 'accent-solid': 'bg-accent-solid', 'on-solid': 'bg-on-solid',
  's-blue': 'bg-s-blue', 's-purple': 'bg-s-purple', 's-red': 'bg-s-red', 's-green': 'bg-s-green', 's-amber': 'bg-s-amber',
  't-blue': 'bg-t-blue', 't-purple': 'bg-t-purple', 't-red': 'bg-t-red', 't-green': 'bg-t-green', 't-amber': 'bg-t-amber',
};

export const SAMPLE_STATUSES = ['pending', 'in_progress', 'blocked', 'done', 'open', 'partial', 'answered', 'pending-review', 'active', 'superseded'] as const;
export const SAMPLE_PRIORITIES = ['P0', 'P1', 'P2', 'P3', ''] as const;
interface SampleLabel { readonly text: string; readonly hue: LabelHue }
export const SAMPLE_LABELS: readonly SampleLabel[] = [
  { text: 'team', hue: 'plain' }, { text: 'design', hue: 'purple' }, { text: 'feature', hue: 'green' },
  { text: 'bug', hue: 'red' }, { text: 'docs', hue: 'blue' },
];
export const SAMPLE_STATUS_TOOLS = [
  { text: 'all', active: true, count: 716 }, { text: 'waiting for approval', active: false, count: 58 }, { text: 'active', active: false, count: 149 },
] as const;
export const SAMPLE_FILTER_PLACEHOLDER = 'Filter by words in the question';

interface SampleCard {
  readonly kind: string; readonly recordKind: RecordKind; readonly id: string; readonly title: string; readonly context: string;
  readonly status: string; readonly labels: readonly SampleLabel[]; readonly foot: string; readonly priority?: string;
}
export const SAMPLE_CARDS: readonly SampleCard[] = [
  { kind: 'Task', recordKind: 'task', id: 'TASK-001', title: 'Scheduled CSV export for saved reports', context: 'In iteration one', status: 'in_progress',
    labels: [{ text: 'design', hue: 'purple' }, { text: 'feature', hue: 'green' }], foot: 'Created 2026-01-10 · 5 decisions' },
  { kind: 'Question', recordKind: 'question', id: 'Q-team-0001', title: 'Retry a failed export once, or alert the creator straight away?', context: 'team → architecture',
    status: 'open', labels: [{ text: 'blocks', hue: 'red' }, { text: 'owner-only', hue: 'plain' }], foot: 'Asked 2026-01-10 · task TASK-001', priority: 'P1' },
  { kind: 'Decision', recordKind: 'decision', id: 'D-T-0001', title: 'A failed export is retried once, then its creator is emailed', context: 'Decided by a team lead',
    status: 'active', labels: [{ text: 'product', hue: 'blue' }], foot: 'Recorded 2026-01-10 · 1 task' },
  { kind: 'Escalation', recordKind: 'escalation', id: 'E-0001', title: 'Does a download link need a sign-in?', context: 'On Q-team-0002 · security zone', status: 'closed',
    labels: [{ text: 'security', hue: 'red' }], foot: 'Opened 2026-01-09 · 1 question' },
  { kind: 'Evidence', recordKind: 'evidence', id: 'EV-team-0001', title: 'AC-1', context: 'For TASK-001 · checked by the build lead', status: 'pass',
    labels: [{ text: 'pkg-sample', hue: 'plain' }], foot: 'Checked 2026-01-09 · 1 task' },
  { kind: 'Action', recordKind: 'action', id: 'A-team-0001', title: 'deploy: the export worker to staging', context: 'Outcome of A-team-0002', status: 'succeeded',
    labels: [{ text: 'install', hue: 'plain' }], foot: 'Done 2026-01-09' },
];

export const SAMPLE_COLUMNS: readonly { readonly text: string; readonly direction?: SortDirection }[] = [
  { text: 'Pri', direction: 'asc' }, { text: 'Id' }, { text: 'Question' }, { text: 'Status' },
];
export const SAMPLE_ROWS = [
  { priority: 'P0', id: 'Q-team-0001', kind: 'question', title: 'Does a download link need a sign-in?', status: 'open' },
  { priority: 'P2', id: 'Q-team-0002', kind: 'question', title: 'Keep the current plan?', status: 'answered' },
] as const;
export const SAMPLE_TOKENS: readonly Token[] = [{ text: 'Blocks ' }, { id: 'TASK-001', kind: 'task' }, { text: ' until ' }, { pr: 42 }];
export const SAMPLE_PR_BASE = 'https://github.com/acme/app/pull/';
export const SAMPLE_NOTE = NOTHING_WAITING_LINE;
export const SAMPLE_PROBLEM: ApiError = { kind: 'not-found' };
export const SAMPLE_SECTIONS = [
  { name: 'Question', text: 'Should the first release include the sorting controls?' },
  { name: 'Options', text: 'A: yes, in the first release. B: no, in the second.' },
] as const;
export const SAMPLE_RECORD_LINKS: readonly RecordRef[] = [{ id: 'Q-billing-0006', kind: 'question' }, { id: 'D-CTO-0007', kind: 'decision' }];

export const SAMPLE_FACTS: readonly { readonly name: string; readonly status?: string; readonly record?: RecordRef; readonly text?: string }[] = [
  { name: 'Status', status: 'open' }, { name: 'Module', text: 'team' }, { name: 'Task', record: { id: 'TASK-001', kind: 'task' } }, { name: 'Asked', text: '2026-01-10' },
];
export const SAMPLE_REPLY_TEXT = 'A. Keep the current plan and review it after the next release.';
export const SAMPLE_HINT = ANSWER_HINT;
export const SAMPLE_TECHNICAL = 'harness owner wrote one record and committed it once.';
