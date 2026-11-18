// The owner's API: the session as a view, and the four writes, each a urlencoded form sent same-origin and read as an envelope or a problem.
import { api, settle, type ApiResult } from './client';
import type { components } from './types.gen';
import type { ViewSource } from './views';

export type OwnerSessionEnvelope = components['schemas']['Envelope_OwnerSessionView_'];
export type OwnerSession = OwnerSessionEnvelope['view'];
export type PreviewEnvelope = components['schemas']['Envelope_PreviewView_'];
export type PreviewView = PreviewEnvelope['view'];
export type WriteEnvelope = components['schemas']['Envelope_CliResult_'];
export type CliResult = WriteEnvelope['view'];
export type OwnerFields = Readonly<Record<string, string>>;

// With this type openapi-fetch's default body serializer writes URLSearchParams, the form the server's strict reader takes.
export const FORM_HEADERS = { 'Content-Type': 'application/x-www-form-urlencoded' } as const;

export const ownerSessionView: ViewSource<OwnerSessionEnvelope> = {
  key: ['/api/owner/session'],
  load: (signal) => api.GET('/api/owner/session', { signal }),
};

export function unlock(code: string): Promise<ApiResult<OwnerSessionEnvelope>> {
  return settle(api.POST('/api/owner/unlock', { body: { code }, headers: FORM_HEADERS }));
}

export function preview(fields: OwnerFields): Promise<ApiResult<PreviewEnvelope>> {
  return settle(api.POST('/api/owner/previews', { body: fields, headers: FORM_HEADERS }));
}

export function reply(fields: OwnerFields): Promise<ApiResult<WriteEnvelope>> {
  return settle(api.POST('/api/owner/replies', { body: fields, headers: FORM_HEADERS }));
}

export function lock(csrf: string): Promise<ApiResult<OwnerSessionEnvelope>> {
  return settle(api.POST('/api/owner/lock', { body: { csrf }, headers: FORM_HEADERS }));
}
