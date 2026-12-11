// Record replies for the record rules' tests, shaped as the API answers them; every value invented.
import type { RecordKind, RecordReply, RelatedRecord } from '../api/resources';

export function reply(kind: RecordKind, fields: Readonly<Record<string, unknown>>, overrides: Partial<RecordReply> = {}): RecordReply {
  return {
    id: 'X-9001', kind, module: 'billing', title: null, statement: null, status: null, recorded_at: null, created_at: null, created_source: 'none',
    fields: { ...fields }, sections: [], answer: null, related: [], mentions: [], acceptance_mentions: [], prs: [], ...overrides,
  };
}

export function relatedRecord(relation: RelatedRecord['relation'], id: string, recordedAt: string | null): RelatedRecord {
  return { relation, id, kind: 'question', module: 'billing', title: null, statement: null, status: null, recorded_at: recordedAt,
    created_at: recordedAt, created_source: recordedAt === null ? 'none' : 'recorded_at', fields: {} };
}

/** The four fields `harness retire` writes, every value invented. */
export const RETIRED_MARK = {
  retired_reason: 'stale', retired_at: '2026-12-10T09:30:12.345Z', retired_by: 'claude-code', retired_decision: 'D-T-9001',
} as const;
