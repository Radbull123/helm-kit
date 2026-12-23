// The chat's calls: the record's newest conversation as memory's HEAD holds it, and one turn, a urlencoded form sent same-origin.
import { api, settle, type ReplyResult } from './client';
import { FORM_HEADERS } from './owner';
import type { Resource } from './resources';
import type { components } from './types.gen';

type Schemas = components['schemas'];
export type ChatReadReply = Schemas['ChatOnReply'] | Schemas['ChatOffReply'];
export type ChatMessage = Schemas['ChatMessage'];
export type ChatTurnReply = Schemas['ChatTurnReply'];
export type ChatTurnForm = Schemas['ChatTurnForm'];

/** One key per record, so a written turn puts the conversation it got back where the panel reads it. */
export function chatKey(id: string): readonly unknown[] {
  return ['chat', id];
}

/** With no record bound the bare read still says whether the chat is on, and, while it is off, how to turn it on. */
export function chatResource(id: string | undefined): Resource<ChatReadReply> {
  return {
    key: chatKey(id ?? ''),
    dropsPreviousValue: true,
    load: (signal) => (id === undefined
      ? api.GET('/api/owner/chat', { signal })
      : api.GET('/api/owner/chat/{record_id}', { params: { path: { record_id: id } }, signal })),
  };
}

export function sendTurn(id: string, fields: ChatTurnForm): Promise<ReplyResult<ChatTurnReply>> {
  return settle(api.POST('/api/owner/chat/{record_id}/turns', { params: { path: { record_id: id } }, body: fields, headers: FORM_HEADERS }));
}
