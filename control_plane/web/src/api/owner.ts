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
export type ChangeForm = Schemas['ChangeForm'];
/** A task status the owner may set, as the API document states it. */
export type FeatureStatus = ChangeForm['to'];
/** One owner move: the change route's fields without the kind and the CSRF token. */
export type StatusMove = Omit<ChangeForm, 'kind' | 'csrf'>;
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
