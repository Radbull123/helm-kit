// What the frame draws from a view's meta: the top bar's links and the foot line
// (pages.py BRAND_HTML, FOOT_PREFIX, SEARCH_PLACEHOLDER, top_links, frame).
import type { Meta } from './api/client';
import { boardPath, DECISIONS_PATH, DESIGN_PATH, QUESTIONS_PATH, WAITING_PATH } from './paths';

export const BRAND = 'Control Plane';
export const SEARCH_PLACEHOLDER = 'Go to id (PROJ-001, Q-team-0001, D-T-0001) or search titles';
export const DESIGN_NAV = 'design';

/** The top-bar key of a module's board, which the router sets on the board's route. */
export function boardNav(module: string): string {
  return `board:${module}`;
}

export interface NavItem {
  readonly key: string;
  readonly to: string;
  readonly label: string;
  readonly count?: number;
}

export function navigationFor(meta: Meta | undefined): readonly NavItem[] {
  const boards = (meta?.modules ?? []).map((module) => ({ key: boardNav(module), to: boardPath(module), label: `${capitalised(module)} board` }));
  const waiting = meta ? { count: meta.waiting_total } : {};
  return [
    ...boards,
    { key: 'questions', to: QUESTIONS_PATH, label: 'Questions' },
    { key: 'decisions', to: DECISIONS_PATH, label: 'Decisions' },
    { key: 'waiting', to: WAITING_PATH, label: 'Waiting for you', ...waiting },
    { key: DESIGN_NAV, to: DESIGN_PATH, label: 'Design book' },
  ];
}

export function footLine(meta: Meta): string {
  return `Read-only view of ${meta.memory_name}, read at ${readTime(meta.loaded_at)}.`;
}

function capitalised(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();  // Python's str.capitalize, as top_links used
}

function readTime(loadedAt: string): string {
  const read = new Date(loadedAt);
  const twoDigits = (part: number) => String(part).padStart(2, '0');
  return `${read.getFullYear()}-${twoDigits(read.getMonth() + 1)}-${twoDigits(read.getDate())} `
    + `${twoDigits(read.getHours())}:${twoDigits(read.getMinutes())}:${twoDigits(read.getSeconds())}`;
}
