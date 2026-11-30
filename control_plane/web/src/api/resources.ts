// Each resource the screens read, its query key and its call, and the reply types, all named from the generated document.
import { api, type ReplyOutcome } from './client';
import type { components, paths } from './types.gen';

type Schemas = components['schemas'];
export type RecordReply = Schemas['RecordReply'];
export type RelatedRecord = Schemas['RelatedRecord'];
export type RecordRef = Schemas['RecordRef'];
export type Section = Schemas['Section'];
export type AnswerReply = Schemas['AnswerReply'];
export type MemoryReply = Schemas['MemoryReply'];
export type SettingsReply = Schemas['SettingsReply'];
export type RecordKind = RecordRef['kind'];
// The server's RecordSummary is a base class, which the document does not name; a related row and a record both are one.
export type RecordSummary = Omit<RecordReply, 'sections' | 'answer' | 'related' | 'mentions' | 'prs'>;
export type RecordApiPath = Extract<keyof paths, `/api/${string}/{record_id}`>;
export type RecordCollection = RecordApiPath extends `/api/${infer Collection}/{record_id}` ? Collection : never;

export interface Resource<Value> {
  readonly key: readonly unknown[];
  readonly load: (signal: AbortSignal) => Promise<ReplyOutcome<Value>>;
}

export function memoryResource(): Resource<MemoryReply> {
  return { key: ['memory'], load: (signal) => api.GET('/api/memory', { signal }) };
}

export function settingsResource(): Resource<SettingsReply> {
  return { key: ['settings'], load: (signal) => api.GET('/api/settings', { signal }) };
}

export function recordResource(collection: RecordCollection, id: string): Resource<RecordReply> {
  const path: RecordApiPath = `/api/${collection}/{record_id}`;
  return { key: ['record', collection, id], load: (signal) => api.GET(path, { params: { path: { record_id: id } }, signal }) };
}
