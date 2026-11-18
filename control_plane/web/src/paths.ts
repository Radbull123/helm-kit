// The app's addresses, each value encoded once, so a name with a space or a slash stays one segment or one value.
export const HOME_PATH = '/';
export const DESIGN_PATH = '/design';
export const QUESTIONS_PATH = '/questions';
export const DECISIONS_PATH = '/decisions';
export const WAITING_PATH = '/waiting';
export const SEARCH_PATH = '/search';
export const UNLOCK_PATH = '/owner/unlock';
// The Waiting list narrowed to what the owner gives a verdict on: decisions and held defaults.
export const WAITING_VERDICTS_PATH = '/waiting?type=decision&type=held-default';

export function recordPath(recordId: string): string {
  return `/r/${encodeURIComponent(recordId)}`;
}

export const BOARD_ROUTE_PATH = '/modules/:module/board';

export function boardPath(module: string): string {
  return `/modules/${encodeURIComponent(module)}/board`;
}

export function questionsPath(module: string): string {
  return `${QUESTIONS_PATH}?module=${encodeURIComponent(module)}`;
}
