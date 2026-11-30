// Whether the address must become the record's own: only once the record shown is the one asked, since the screen keeps the
// previous record while the next loads, and replacing on the previous one would send the owner to the wrong record.
import type { RecordCollection, RecordReply } from '../api/resources';
import { RECORD_COLLECTIONS, recordPath } from '../paths';

export interface AskedRecord {
  readonly collection: RecordCollection;
  readonly id: string;
}

export function replacementPath(shown: RecordReply | undefined, asked: AskedRecord): string | null {
  if (shown === undefined || shown.id !== asked.id || RECORD_COLLECTIONS[shown.kind] === asked.collection) return null;
  return recordPath(shown);
}
