// What the frame draws from the memory reply: the top bar's links and the foot's lines.
import type { MemoryReply } from './api/resources';
import { boardPath, DECISIONS_PATH, DESIGN_PATH, QUESTIONS_PATH, WAITING_PATH } from './paths';

export const BRAND = 'Control Plane';
export const SEARCH_PLACEHOLDER = 'Go to id (PROJ-001, Q-team-0001, D-T-0001) or search titles';
export const QUESTIONS_NAV = 'questions';
export const DECISIONS_NAV = 'decisions';
export const WAITING_NAV = 'waiting';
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

// The waiting link carries how many records wait for the owner, once that is known.
export function navigationFor(memory: MemoryReply | undefined, waitingCount?: number): readonly NavItem[] {
  const boards = (memory?.modules ?? []).map((module) => ({ key: boardNav(module), to: boardPath(module), label: `${capitalised(module)} board` }));
  return [
    ...boards,
    { key: QUESTIONS_NAV, to: QUESTIONS_PATH, label: 'Questions' },
    { key: DECISIONS_NAV, to: DECISIONS_PATH, label: 'Decisions' },
    { key: WAITING_NAV, to: WAITING_PATH, label: 'Waiting for you', count: waitingCount },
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

// Local time, as main's stamp_text wrote it.
export function readTime(moment: string): string {
  const read = new Date(moment);
  const padded = (part: number) => String(part).padStart(TIME_PART_DIGITS, '0');
  return `${read.getFullYear()}-${padded(read.getMonth() + 1)}-${padded(read.getDate())} `
    + `${padded(read.getHours())}:${padded(read.getMinutes())}:${padded(read.getSeconds())}`;
}
