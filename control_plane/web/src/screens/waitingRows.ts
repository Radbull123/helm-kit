// What a row of the Waiting list says under its title: the item's id, its type, and how long it has waited.
import { typeLabel, type WaitingItem } from '../blocks/waitingTypes';

const DAY_MS = 24 * 60 * 60 * 1000;
const ROW_SEPARATOR = ' · ';

/** Whole calendar days from the day the item was created to the browser's today. */
export function waited(created: string, today: Date): string {
  if (!created) return '';
  const days = Math.round((Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()) - Date.parse(`${created}T00:00:00Z`)) / DAY_MS);
  return days === 0 ? 'today' : `${days} day${days === 1 ? '' : 's'}`;
}

export function rowMeta(item: WaitingItem, today: Date): string {
  return [item.id, typeLabel(item.type), waited(item.created, today)].filter((part) => part !== '').join(ROW_SEPARATOR);
}
