// Search: what its address offers.
import type { AddressSpec } from '../lists/listAddress';

export const SEARCH_ADDRESS = { q: { kind: 'text' } } as const satisfies AddressSpec;
