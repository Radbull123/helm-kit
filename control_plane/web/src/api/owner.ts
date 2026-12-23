// The owner's calls: the access read and the owner-session read as resources, and the owner POSTs, each a urlencoded form sent
// same-origin and settled to one reply or one problem.
import { api, settle, type ReplyResult } from './client';
import type { Resource } from './resources';
import type { components } from './types.gen';

type Schemas = components['schemas'];
export type AccessReply = Schemas['AccessReply'];
export type OwnerSessionReply = Schemas['OwnerSessionReply'];
export type ReplyTargetReply = Schemas['ReplyTargetReply'];
export type PreviewForm = Schemas['PreviewForm'];
export type WriteForm = Schemas['WriteForm'];
export type PreviewReply = Schemas['PreviewReply'];
export type CliResult = Schemas['CliResult'];
export type CliPreview = Schemas['CliPreview'];
/** A task status the owner may set, as the API document states it. */
export type FeatureStatus = Schemas['StatusForm']['to'];
/** One owner move: the change route's fields without the kind and the CSRF token. */
export type StatusMove = Omit<Schemas['StatusForm'], 'kind' | 'csrf'>;
/** One comment of the owner's: the change route's fields without the CSRF token. */
export type OwnerComment = Omit<Schemas['CommentForm'], 'csrf'>;
/** One click on a checklist, approve, reject or add: the change route's fields without the CSRF token. */
export type ChecklistClick = Omit<Schemas['ItemForm'], 'csrf'> | Omit<Schemas['AddItemForm'], 'csrf'>;
/** Every status a task may have, in the order a status control lists them. */
export const FEATURE_STATUSES = ['pending', 'in_progress', 'blocked', 'done', 'retired'] as const satisfies readonly FeatureStatus[];
/** Fails to compile when a status is added to FeatureStatus but not listed in FEATURE_STATUSES. */
type MissingStatus = Exclude<FeatureStatus, (typeof FEATURE_STATUSES)[number]>;
const ALL_STATUSES_LISTED: [MissingStatus] extends [never] ? true : never = true;

export function isFeatureStatus(status: string | null): status is FeatureStatus {
  return (FEATURE_STATUSES as readonly (string | null)[]).includes(status);
}

// With this type openapi-fetch's default body serializer writes URLSearchParams, the form the server's strict reader takes.
export const FORM_HEADERS = { 'Content-Type': 'application/x-www-form-urlencoded' } as const;
export const WORDS_MAX_LENGTH = 2000;  // owner/forms.py's MAX_WORDS, the limit of any words the owner sends
const FORM_MAX_BYTES = 8192;  // owner/transport.py's MAX_BODY_BYTES, the limit of a preview, a write and a change
const TURN_ID_BYTES = 16;
/** One key for the login's state, so an unlock or a lock puts its reply where every part reads it. */
export const OWNER_SESSION_KEY = ['owner-session'] as const;

export function accessResource(): Resource<AccessReply> {
  return { key: ['access'], load: (signal) => api.GET('/api/access', { signal }) };
}

export function ownerSessionResource(): Resource<OwnerSessionReply> {
  return { key: OWNER_SESSION_KEY, load: (signal) => api.GET('/api/owner/session', { signal }) };
}

export function unlock(code: string): Promise<ReplyResult<OwnerSessionReply>> {
  return settle(api.POST('/api/owner/unlock', { body: { code }, headers: FORM_HEADERS }));
}

export function lock(csrf: string): Promise<ReplyResult<OwnerSessionReply>> {
  return settle(api.POST('/api/owner/lock', { body: { csrf }, headers: FORM_HEADERS }));
}

export function ownerTargetResource(id: string): Resource<ReplyTargetReply> {
  return { key: ['owner-target', id], load: (signal) => api.GET('/api/owner/targets/{record_id}', { params: { path: { record_id: id } }, signal }) };
}

export function preview(fields: PreviewForm): Promise<ReplyResult<PreviewReply>> {
  return settle(api.POST('/api/owner/previews', { body: fields, headers: FORM_HEADERS }));
}

export function write(fields: WriteForm): Promise<ReplyResult<CliResult>> {
  return settle(api.POST('/api/owner/writes', { body: fields, headers: FORM_HEADERS }));
}

export function change(move: StatusMove, csrf: string): Promise<ReplyResult<CliResult>> {
  return settle(api.POST('/api/owner/changes', { body: { kind: 'status', ...move, csrf }, headers: FORM_HEADERS }));
}

/** The id harness keeps a comment under. getRandomValues, unlike randomUUID, needs no https. */
export function newTurnId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(TURN_ID_BYTES)), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function postChange(change: OwnerComment | ChecklistClick, csrf: string): Promise<ReplyResult<CliResult>> {
  return settle(api.POST('/api/owner/changes', { body: { ...change, csrf }, headers: FORM_HEADERS }));
}

/** Whether the server takes this form: its words in characters, as Python counts them, and the whole form in the bytes it is sent as. */
export function formFits(form: Readonly<Record<string, string>>, words: string): boolean {
  return [...words].length <= WORDS_MAX_LENGTH && new URLSearchParams(form).toString().length <= FORM_MAX_BYTES;
}
