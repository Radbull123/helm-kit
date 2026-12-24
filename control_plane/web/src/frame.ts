// What the frame draws from the memory reply: the top bar's links and the foot's lines.
import type { MemoryReply, WaitingReply } from './api/resources';
import { withLabel } from './lists/listAddress';
import { boardPath, DECISIONS_PATH, DESIGN_PATH, DIGEST_PATH, QUESTIONS_PATH, WAITING_PATH } from './paths';

export const BRAND = 'Control Plane';
export const SEARCH_PLACEHOLDER = 'Go to id (PROJ-001, Q-team-0001, D-T-0001) or search titles';
export const QUESTIONS_NAV = 'questions';
export const DECISIONS_NAV = 'decisions';
export const WAITING_NAV = 'waiting';
export const DIGEST_NAV = 'digest';
export const DESIGN_NAV = 'design';
const TIME_PART_DIGITS = 2;

export interface NavItem {
  readonly key: string;
  readonly to: string;
  readonly label: string;
  readonly count?: number;
}

/** The top-bar key of a module's board. */
export function boardNav(module: string): string {
  return `board:${module}`;
}

// The waiting link carries how many records wait for the owner or cannot be read, once that is known; links between the four list screens keep the label.
export function navigationFor(memory: MemoryReply | undefined, waiting?: WaitingReply, keptLabel = ''): readonly NavItem[] {
  const boards = (memory?.modules ?? []).map((module) => ({ key: boardNav(module), to: withLabel(boardPath(module), keptLabel), label: `${capitalised(module)} board` }));
  return [
    ...boards,
    { key: QUESTIONS_NAV, to: withLabel(QUESTIONS_PATH, keptLabel), label: 'Questions' },
    { key: DECISIONS_NAV, to: withLabel(DECISIONS_PATH, keptLabel), label: 'Decisions' },
    { key: WAITING_NAV, to: withLabel(WAITING_PATH, keptLabel), label: 'Waiting for you', count: waiting && waiting.items.length + waiting.unread.length },
    { key: DIGEST_NAV, to: DIGEST_PATH, label: 'Digest' },
    { key: DESIGN_NAV, to: DESIGN_PATH, label: 'Design book' },
  ];
}

export function footLine(memory: MemoryReply): string {
  return `Read-only view of ${memory.name}, read at ${readTime(memory.loaded_at)}.`;
}

export function reloadNote(memory: MemoryReply): string | null {
  const failure = memory.reload_failure;
  if (!failure) return null;
  return `Memory could not be re-read at ${readTime(failure.at)} (${failure.error}). Showing the copy read at ${readTime(memory.loaded_at)}.`;
}

function capitalised(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();  // Python's str.capitalize, as main's top links used
}

// Local time as YYYY-MM-DD HH:MM:SS.
export function readTime(moment: string): string {
  const read = new Date(moment);
  const padded = (part: number) => String(part).padStart(TIME_PART_DIGITS, '0');
  return `${read.getFullYear()}-${padded(read.getMonth() + 1)}-${padded(read.getDate())} `
    + `${padded(read.getHours())}:${padded(read.getMinutes())}:${padded(read.getSeconds())}`;
}
