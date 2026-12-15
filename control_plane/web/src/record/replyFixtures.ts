// Record replies for the record rules' tests, shaped as the API answers them; every value invented.
import type { RecordKind, RecordReply, RelatedRecord } from '../api/resources';

export function reply(kind: RecordKind, fields: Readonly<Record<string, unknown>>, overrides: Partial<RecordReply> = {}): RecordReply {
  return {
    id: 'X-9001', kind, module: 'billing', title: null, statement: null, status: null, recorded_at: null, created_at: null, created_source: 'none',
    settled_by: null, fields: { ...fields }, sections: [], answer: null, related: [], mentions: [], acceptance_mentions: [], prs: [], checklist: null, ...overrides,
  };
}

export type ChecklistRow = NonNullable<RecordReply['checklist']>[number];

export function checklistRow(id: string, overrides: Partial<ChecklistRow> = {}): ChecklistRow {
  return { id, text: `${id}: an invented item`, state: 'missing', deciding: null, older: [], ...overrides };
}

export function relatedRecord(relation: RelatedRecord['relation'], id: string, recordedAt: string | null): RelatedRecord {
  return { relation, id, kind: 'question', module: 'billing', title: null, statement: null, status: null, recorded_at: recordedAt,
    created_at: recordedAt, created_source: recordedAt === null ? 'none' : 'recorded_at', fields: {}, settled_by: null };
}
