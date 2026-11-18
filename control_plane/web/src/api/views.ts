// Where each screen's view comes from: its query key and its call, typed by the generated paths.
import { api, type ReplyOutcome, type ViewEnvelope } from './client';
import type { components } from './types.gen';

export interface ViewSource<Envelope extends ViewEnvelope> {
  readonly key: readonly unknown[];
  readonly load: (signal: AbortSignal) => Promise<ReplyOutcome<Envelope>>;
}

export type HomeEnvelope = components['schemas']['Envelope_HomeView_'];

export const homeView: ViewSource<HomeEnvelope> = {
  key: ['/api/home'],
  load: (signal) => api.GET('/api/home', { signal }),
};
