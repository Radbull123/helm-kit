// The waiting list on screen: what its address offers, the reads it asks the API for, its chips, the opened item and its
// neighbours, how long an item has waited and what the owner is asked. Which records wait, and why, is the server's.
import type { AddressSpec, Chosen } from '../lists/listAddress';
import { PRIORITY_GROUPS } from '../lists/recordGroups';
import { WAITING_REASONS } from './reasonLabels';

export const WAITING_ORDERS = ['priority', 'oldest', 'newest'] as const;
export type WaitingOrder = (typeof WAITING_ORDERS)[number];
const DEFAULT_ORDER: WaitingOrder = 'priority';
// The old page's names, so its links and the decisions list's verdicts link open the same list.
export const WAITING_ADDRESS = {
  type: { kind: 'choices', values: WAITING_REASONS },
  module: { kind: 'name' },
  priority: { kind: 'choice', values: PRIORITY_GROUPS, fallback: '' },
  order: { kind: 'choice', values: WAITING_ORDERS, fallback: DEFAULT_ORDER },
  open: { kind: 'name' },
} as const satisfies AddressSpec;
export type WaitingChosen = Chosen<typeof WAITING_ADDRESS>;
