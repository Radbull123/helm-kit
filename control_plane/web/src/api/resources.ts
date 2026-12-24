// Each resource the screens read, its query key and its call, and the reply types, all named from the generated document.
import { api, type ReplyOutcome } from './client';
import type { components, paths } from './types.gen';

type Schemas = components['schemas'];
export type RecordReply = Schemas['RecordReply'];
/** The ids a record's texts may link: the records its reply names and the acceptance items other tasks hold. */
export type NamedIds = Pick<RecordReply, 'mentions' | 'acceptance_mentions'>;
export type RelatedRecord = Schemas['RelatedRecord'];
export type RecordRef = Schemas['RecordRef'];
export type AcceptanceRef = Schemas['AcceptanceRef'];
export type Section = Schemas['Section'];
export type AnswerReply = Schemas['AnswerReply'];
export type UnresolvedBrief = Schemas['BriefUnresolvedReply'];
export type MemoryReply = Schemas['MemoryReply'];
export type SettingsReply = Schemas['SettingsReply'];
export type OwnerDecidesReply = Schemas['OwnerDecidesReply'];
export type DigestsReply = Schemas['DigestsReply'];
export type DigestListed = Schemas['DigestListed'];
export type DigestDayView = Schemas['DayView'];
export type RecordKind = RecordRef['kind'];
export type ThreadPage = Schemas['ThreadReply'];
export type Turn = Schemas['Turn'];
export type ThreadEntry = Schemas['ThreadEntry'];
// The server's RecordSummary is a base class, which the document does not name; a related row and a record both are one.
export type RecordSummary = Omit<RecordReply, 'sections' | 'answer' | 'related' | 'mentions' | 'acceptance_mentions' | 'prs' | 'checklist' | 'brief'>;
// The owner's target read and the waiting list's decides read share the record routes' path shape but are no collection of records.
export type RecordApiPath = Exclude<Extract<keyof paths, `/api/${string}/{record_id}`>, `/api/owner/${string}` | `/api/waiting/${string}`>;
export type RecordCollection = RecordApiPath extends `/api/${infer Collection}/{record_id}` ? Collection : never;
export type CollectionReply = Schemas['CollectionReply'];
// The query each listed collection documents, named from the generated document, so a parameter the API drops stops vue-tsc.
export interface ListQueries {
  readonly tasks: NonNullable<paths['/api/tasks']['get']['parameters']['query']>;
  readonly questions: NonNullable<paths['/api/questions']['get']['parameters']['query']>;
  readonly decisions: NonNullable<paths['/api/decisions']['get']['parameters']['query']>;
}
export type ListedCollection = keyof ListQueries;
export type TaskListQuery = ListQueries['tasks'];
export type QuestionListQuery = ListQueries['questions'];
export type DecisionListQuery = ListQueries['decisions'];
export type RecordListQuery = NonNullable<paths['/api/records']['get']['parameters']['query']>;
export type WaitingReply = Schemas['WaitingReply'];
export type WaitingEntry = Schemas['WaitingEntry'];
// pydantic writes a Literal field as an inline enum, not a named schema, so the reasons are named from the entry.
export type WaitingReason = WaitingEntry['reason'];
export type WaitingListQuery = NonNullable<paths['/api/waiting']['get']['parameters']['query']>;

export interface Resource<Value> {
  readonly key: readonly unknown[];
  readonly load: (signal: AbortSignal) => Promise<ReplyOutcome<Value>>;
  /** Set for a read that answers about one record: while another key loads, the last key's value is not shown in its place. */
  readonly dropsPreviousValue?: boolean;
}

export function memoryResource(): Resource<MemoryReply> {
  return { key: ['memory'], load: (signal) => api.GET('/api/memory', { signal }) };
}

export function settingsResource(): Resource<SettingsReply> {
  return { key: ['settings'], load: (signal) => api.GET('/api/settings', { signal }) };
}

/** The key of one record's read; every read of that record starts with it, so a write can read them all again by prefix. */
export function recordKey(collection: RecordCollection, id: string): readonly ['record', RecordCollection, string] {
  return ['record', collection, id];
}

export function recordResource(collection: RecordCollection, id: string): Resource<RecordReply> {
  const path: RecordApiPath = `/api/${collection}/{record_id}`;
  return { key: recordKey(collection, id), load: (signal) => api.GET(path, { params: { path: { record_id: id } }, signal }) };
}

/** The record page's read: a task's own page alone asks for its checklist, so a hover card or a list never pays for it. */
export function recordPageResource(collection: RecordCollection, id: string): Resource<RecordReply> {
  if (collection !== 'tasks') return recordResource(collection, id);
  return { key: [...recordKey(collection, id), 'checklist'],
    load: (signal) => api.GET('/api/tasks/{record_id}', { params: { path: { record_id: id }, query: { checklist: true } }, signal }) };
}

/** Under the record's own key, so a write that reads the record again reads its history too. */
export function threadKey(collection: RecordCollection, id: string): readonly unknown[] {
  return [...recordKey(collection, id), 'thread'];
}

/** The newest page of a record's history, or the page before the entry `before` names. */
export function readThreadPage(id: string, before: string | null, signal: AbortSignal): Promise<ReplyOutcome<ThreadPage>> {
  return api.GET('/api/records/{record_id}/thread', { params: { path: { record_id: id }, query: before === null ? {} : { before } }, signal });
}

type ListLoaders = {
  readonly [Collection in ListedCollection]: (query: ListQueries[Collection], signal: AbortSignal) => Promise<ReplyOutcome<CollectionReply>>
};
// One loader per listed collection, each typed by its own route's query; the mapped type keeps a collection and its query
// together, so the generic call below needs no cast.
const LIST_LOADERS: ListLoaders = {
  tasks: (query, signal) => api.GET('/api/tasks', { params: { query }, signal }),
  questions: (query, signal) => api.GET('/api/questions', { params: { query }, signal }),
  decisions: (query, signal) => api.GET('/api/decisions', { params: { query }, signal }),
};

/** The key prefix of every list of one collection, whatever its query. */
export function collectionKey(collection: ListedCollection): readonly ['collection', ListedCollection] {
  return ['collection', collection];
}

export function collectionResource<Collection extends ListedCollection>(collection: Collection, query: ListQueries[Collection]): Resource<CollectionReply> {
  const load = LIST_LOADERS[collection];
  return { key: [...collectionKey(collection), query], load: (signal) => load(query, signal) };
}

export function recordsResource(query: RecordListQuery): Resource<CollectionReply> {
  return { key: ['records', query], load: (signal) => api.GET('/api/records', { params: { query }, signal }) };
}

/** The key prefix of every Waiting for you read, whatever its query: the top bar's count and the Waiting screen. */
export const WAITING_KEY = ['waiting'] as const;

export function waitingResource(query: WaitingListQuery): Resource<WaitingReply> {
  return { key: [...WAITING_KEY, query], load: (signal) => api.GET('/api/waiting', { params: { query }, signal }) };
}

export function ownerDecidesResource(id: string): Resource<OwnerDecidesReply> {
  return {
    key: ['owner-decides', id], dropsPreviousValue: true,
    load: (signal) => api.GET('/api/waiting/decides/{record_id}', { params: { path: { record_id: id } }, signal }),
  };
}

export function digestsResource(): Resource<DigestsReply> {
  return { key: ['digests'], load: (signal) => api.GET('/api/digests', { signal }) };
}

/** One day's view; while another day loads, the last one is not shown under its address. */
export function digestDayResource(day: string): Resource<DigestDayView> {
  return {
    key: ['digest', day], dropsPreviousValue: true,
    load: (signal) => api.GET('/api/digests/{day}', { params: { path: { day } }, signal }),
  };
}
