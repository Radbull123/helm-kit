// Vue Query's defaults for the whole app, which the screens' tests use too: the pane answers on this machine, so it is asked even
// while the browser reports offline.
import type { DefaultOptions } from '@tanstack/vue-query';

export const QUERY_DEFAULTS = { queries: { networkMode: 'always' }, mutations: { networkMode: 'always' } } as const satisfies DefaultOptions;
