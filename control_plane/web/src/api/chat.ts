// The chat's calls: the record's newest conversation as memory's HEAD holds it, and one turn, a urlencoded form sent same-origin.
import { api } from './client';
import type { Resource } from './resources';
import type { components } from './types.gen';

type Schemas = components['schemas'];
export type ChatReadReply = Schemas['ChatOnReply'] | Schemas['ChatOffReply'];

/** One key per record, so a written turn puts the conversation it got back where the panel reads it. */
export function chatKey(id: string): readonly unknown[] {
  return ['chat', id];
}

export function chatResource(id: string): Resource<ChatReadReply> {
  return { key: chatKey(id), load: (signal) => api.GET('/api/owner/chat/{record_id}', { params: { path: { record_id: id } }, signal }) };
}
