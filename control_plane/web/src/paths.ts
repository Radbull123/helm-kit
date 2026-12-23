// The app's addresses, each value encoded once, so an id with a space or a slash stays one segment.
import type { AcceptanceRef, RecordCollection, RecordKind, RecordRef } from './api/resources';
import type { operations } from './api/types.gen';

export const HOME_PATH = '/';
export const DESIGN_PATH = '/design';
export const QUESTIONS_PATH = '/questions';
export const DECISIONS_PATH = '/decisions';
export const WAITING_PATH = '/waiting';
export const SEARCH_PATH = '/search';
// Where the owner gives verdicts on decisions: the waiting screen, cut to decisions and held defaults.
export const WAITING_DECISIONS_PATH = '/waiting?type=decision&type=held-default';
export const DIGEST_PATH = '/digest';
export const DIGEST_ROUTE_PATH = '/digest/:day?';

/** One day's own address; `/digest` alone opens the newest. */
export function digestDayPath(day: string): string {
  return `${DIGEST_PATH}/${encodeURIComponent(day)}`;
}
export const UNLOCK_PATH = '/unlock';
/** The query the access line's Lock leaves on the Unlock screen, so the screen says the login ended. */
export const UNLOCK_ENDED_QUERY = 'ended';
/** The Reply page's old address: it now opens the record's own page. */
export const REPLY_ROUTE_PATH = '/reply/:id';

// Each record lives in its kind's collection, the plural RELATION_OF_KIND (memory/graph.py) gives it.
export const RECORD_COLLECTIONS = {
  task: 'tasks', question: 'questions', decision: 'decisions', escalation: 'escalations', evidence: 'evidence', action: 'actions',
} as const satisfies Record<RecordKind, RecordCollection>;

// FastAPI names each record route's operation `${kind}_record_api_${collection}__record_id__get`; a collection renamed on
// either side leaves an operation unserved, and this line stops vue-tsc.
type RecordOperation = { [Kind in RecordKind]: `${Kind}_record_api_${(typeof RECORD_COLLECTIONS)[Kind]}__record_id__get` }[RecordKind];
type UnservedRecordOperation = Exclude<RecordOperation, keyof operations>;
export const RECORD_ROUTES_AGREE: [UnservedRecordOperation] extends [never] ? true : UnservedRecordOperation = true;

export const RECORD_ROUTE_PATH = `/:collection(${Object.values(RECORD_COLLECTIONS).join('|')})/:id`;

export function recordPath(record: RecordRef): string {
  return `/${RECORD_COLLECTIONS[record.kind]}/${encodeURIComponent(record.id)}`;
}

/** What a linked id stands for: a record, or an acceptance item with the task that holds it. */
export type CardTarget = RecordRef | ({ readonly kind: 'acceptance' } & AcceptanceRef);

/** The record whose route and page answer for a target: the record itself, or the task that holds the item. */
export function recordOf(target: CardTarget): RecordRef {
  return target.kind === 'acceptance' ? { kind: 'task', id: target.task } : target;
}

export function targetPath(target: CardTarget): string {
  return recordPath(recordOf(target));
}

export const BOARD_ROUTE_PATH = '/modules/:module/board';

/** A module's board, drawn by the app. */
export function boardPath(module: string): string {
  return `/modules/${encodeURIComponent(module)}/board`;
}
