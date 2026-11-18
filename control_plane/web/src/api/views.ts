// Where each screen's view comes from: its query key and its call, typed by the generated paths.
import { api, type ReplyOutcome, type ViewEnvelope } from './client';
import type { RecordCollection } from './tokens';
import type { components, paths } from './types.gen';

export interface ViewSource<Envelope extends ViewEnvelope> {
  readonly key: readonly unknown[];
  readonly load: (signal: AbortSignal) => Promise<ReplyOutcome<Envelope>>;
}

export type HomeEnvelope = components['schemas']['Envelope_HomeView_'];

export const homeView: ViewSource<HomeEnvelope> = {
  key: ['/api/home'],
  load: (signal) => api.GET('/api/home', { signal }),
};

// The four lists' query parameters, as the query models document them in OpenAPI: `iteration`, `status`, `sort`, `dir`, `retired`;
// `module`, `state`, `priority`, `blocking`, `q`; `by`, `limit`; `type`, `order`, `open`.
type ListPaths = {
  readonly board: '/api/modules/{module}/board';
  readonly questions: '/api/questions';
  readonly decisions: '/api/decisions';
  readonly waiting: '/api/waiting';
};
export type ListName = keyof ListPaths;
export type ListQuery<Name extends ListName> = Required<NonNullable<paths[ListPaths[Name]]['get']['parameters']['query']>>;

export type BoardEnvelope = components['schemas']['Envelope_BoardView_'];

export function boardView(module: string, query: ListQuery<'board'>): ViewSource<BoardEnvelope> {
  return {
    key: ['/api/modules/{module}/board', module, query],
    load: (signal) => api.GET('/api/modules/{module}/board', { params: { path: { module }, query }, signal }),
  };
}

export type SearchEnvelope = components['schemas']['Envelope_SearchView_'];

export function searchView(words: string): ViewSource<SearchEnvelope> {
  return {
    key: ['/api/search', words],
    load: (signal) => api.GET('/api/search', { params: { query: { q: words } }, signal }),
  };
}

export type QuestionsEnvelope = components['schemas']['Envelope_QuestionsView_'];

export function questionsView(query: ListQuery<'questions'>): ViewSource<QuestionsEnvelope> {
  return {
    key: ['/api/questions', query],
    load: (signal) => api.GET('/api/questions', { params: { query }, signal }),
  };
}

export type DecisionsEnvelope = components['schemas']['Envelope_DecisionsView_'];

export function decisionsView(query: ListQuery<'decisions'>): ViewSource<DecisionsEnvelope> {
  return {
    key: ['/api/decisions', query],
    load: (signal) => api.GET('/api/decisions', { params: { query }, signal }),
  };
}

export type RecordEnvelope = components['schemas']['Envelope_RecordView_'];
export type RecordView = RecordEnvelope['view'];
type RecordApiPath = `/api/${RecordCollection}/{record_id}`;

export function recordView(collection: RecordCollection, recordId: string): ViewSource<RecordEnvelope> {
  const path: RecordApiPath = `/api/${collection}/{record_id}`;
  return { key: [path, recordId], load: (signal) => api.GET(path, { params: { path: { record_id: recordId } }, signal }) };
}

export type WaitingEnvelope = components['schemas']['Envelope_WaitingView_'];

export function waitingView(query: ListQuery<'waiting'>): ViewSource<WaitingEnvelope> {
  return {
    key: ['/api/waiting', query],
    load: (signal) => api.GET('/api/waiting', { params: { query }, signal }),
  };
}
