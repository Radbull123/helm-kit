// Record replies for the record rules' tests, shaped as the API answers them; every value invented.
import type { RecordKind, RecordReply, RelatedRecord, UnresolvedBrief } from '../api/resources';

/** Where a part draws a record's Brief block, and a line of the invented brief that block shows. */
export const BRIEF_BLOCK = '[aria-label="Brief"]';
export const SHOWN_LINE = 'Number invoices per calendar year.';
export const SHOWN_BRIEF: RecordReply['brief'] = {
  state: 'shown', file: 'modules/billing/domain/briefs.md', anchor: 'X-9001', text: `Yearly numbers · X-9001 · Series\n\n${SHOWN_LINE}`,
};
/** Where a part draws a record's Summary block. */
export const SUMMARY_BLOCK = '[aria-label="Summary"]';
export const MISSING_FILE_BRIEF: UnresolvedBrief = {
  state: 'unresolved', file: 'modules/billing/domain/absent.md', anchor: 'X-9001', module: 'billing', reason: 'no-file',
};

export function reply(kind: RecordKind, fields: Readonly<Record<string, unknown>>, overrides: Partial<RecordReply> = {}): RecordReply {
  return {
    id: 'X-9001', kind, module: 'billing', title: null, statement: null, status: null, recorded_at: null, created_at: null, created_source: 'none',
    settled_by: null, fields: { ...fields }, sections: [], answer: null, related: [], mentions: [], acceptance_mentions: [], prs: [], checklist: null, brief: null, ...overrides,
  };
}

export type ChecklistRow = NonNullable<RecordReply['checklist']>[number];

export function checklistRow(id: string, overrides: Partial<ChecklistRow> = {}): ChecklistRow {
  return { id, text: `${id}: an invented item`, tag: 't1f0c9a7e', state: 'missing', deciding: null, older: [], ...overrides };
}

export function relatedRecord(relation: RelatedRecord['relation'], id: string, recordedAt: string | null): RelatedRecord {
  return { relation, id, kind: 'question', module: 'billing', title: null, statement: null, status: null, recorded_at: recordedAt,
    created_at: recordedAt, created_source: recordedAt === null ? 'none' : 'recorded_at', fields: {}, settled_by: null };
}
