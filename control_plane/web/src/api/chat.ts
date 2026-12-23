// The chat's calls: the open chat or the record's newest conversation, Start and Finish, and one turn, each a form sent same-origin.
import { api, settle, type ReplyResult } from './client';
import { FORM_HEADERS } from './owner';
import type { Resource } from './resources';
import type { components } from './types.gen';

type Schemas = components['schemas'];
export type ChatReadReply = Schemas['ChatReadReply'];
export type ChatButton = 'start' | 'finish';
export type ChatMessage = Schemas['ChatMessage'];
export type ChatTurnReply = Schemas['ChatTurnReply'];
export type ChatTurnForm = Schemas['ChatTurnForm'];

/** One key per record, so a written turn puts the conversation it got back where the panel reads it. */
export const CHAT_KEY = ['chat'] as const;
export function chatKey(id: string | undefined): readonly unknown[] {
  return [...CHAT_KEY, id ?? ''];
}

/** With no record bound the bare read still finds a chat the owner left open. */
export function chatResource(id: string | undefined, staysOpen: boolean): Resource<ChatReadReply> {
  return {
    key: chatKey(id),
    dropsPreviousValue: !staysOpen,
    load: (signal) => (id === undefined
      ? api.GET('/api/owner/chat', { signal })
      : api.GET('/api/owner/chat/{record_id}', { params: { path: { record_id: id } }, signal })),
  };
}

export function sendTurn(id: string, fields: ChatTurnForm): Promise<ReplyResult<ChatTurnReply>> {
  return settle(api.POST('/api/owner/chat/{record_id}/turns', { params: { path: { record_id: id } }, body: fields, headers: FORM_HEADERS }));
}

export function pressChat(id: string, button: ChatButton, csrf: string): Promise<ReplyResult<ChatReadReply>> {
  return settle(api.POST(`/api/owner/chat/{record_id}/${button}`, { params: { path: { record_id: id } }, body: { csrf }, headers: FORM_HEADERS }));
}
