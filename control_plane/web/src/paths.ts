// The app's addresses, each value encoded once, so a name with a space or a slash stays one segment or one value.
import type { RecordKind } from './api/tokens';
import type { operations } from './api/types.gen';

export const HOME_PATH = '/';
export const DESIGN_PATH = '/design';
export const QUESTIONS_PATH = '/questions';
export const DECISIONS_PATH = '/decisions';
export const WAITING_PATH = '/waiting';
export const SEARCH_PATH = '/search';
export const UNLOCK_PATH = '/owner/unlock';
// The Waiting list narrowed to what the owner gives a verdict on: decisions and held defaults.
export const WAITING_VERDICTS_PATH = '/waiting?type=decision&type=held-default';

// Each record lives in its kind's collection, the plural the server's RELATION_OF_KIND (memory/graph.py) gives it.
export const RECORD_COLLECTIONS = {
  task: 'tasks', question: 'questions', decision: 'decisions', escalation: 'escalations', evidence: 'evidence', action: 'actions',
} as const satisfies Record<RecordKind, string>;
export type RecordCollection = (typeof RECORD_COLLECTIONS)[RecordKind];
export interface RecordRef { readonly id: string; readonly kind: RecordKind }

// Each kind's record route, by the operation id FastAPI names it with (route name `${kind}_record`, fastapi/utils.py); a collection
// renamed or swapped on either side leaves an operation unserved, and this line stops vue-tsc.
type RecordOperation = { [Kind in RecordKind]: `${Kind}_record_api_${(typeof RECORD_COLLECTIONS)[Kind]}__record_id__get` }[RecordKind];
type UnservedRecordOperation = Exclude<RecordOperation, keyof operations>;
export const RECORD_ROUTES_AGREE: [UnservedRecordOperation] extends [never] ? true : UnservedRecordOperation = true;

export const RECORD_ROUTE_PATH = `/:collection(${Object.values(RECORD_COLLECTIONS).join('|')})/:id`;

export function recordPath(record: RecordRef): string {
  return `/${RECORD_COLLECTIONS[record.kind]}/${encodeURIComponent(record.id)}`;
}

export const BOARD_ROUTE_PATH = '/modules/:module/board';

export function boardPath(module: string): string {
  return `/modules/${encodeURIComponent(module)}/board`;
}

export function questionsPath(module: string): string {
  return `${QUESTIONS_PATH}?module=${encodeURIComponent(module)}`;
}
