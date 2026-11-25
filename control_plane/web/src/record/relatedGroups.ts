// A record's related records, grouped by relation in main's order, newest first within a group.
import type { RelatedRecord } from '../api/resources';

type Relation = RelatedRecord['relation'];

export interface RelatedGroup {
  readonly relation: Relation;
  readonly label: string;
  readonly items: readonly RelatedRecord[];
}

const RELATION_ORDER = ['tasks', 'questions', 'decisions', 'escalations', 'evidence', 'actions', 'mentioned_in'] as const satisfies readonly Relation[];
const RELATION_LABELS = {
  tasks: 'Tasks', questions: 'Questions', decisions: 'Decisions', escalations: 'Escalations', evidence: 'Evidence',
  actions: 'Actions (external steps)', mentioned_in: 'Mentioned in',
} as const satisfies Record<Relation, string>;

// Plain code-point order, as Python's, so ISO times and ids sort as main sorted them.
function compareText(first: string, second: string): number {
  if (first === second) return 0;
  return first < second ? -1 : 1;
}

function newestFirst(first: RelatedRecord, second: RelatedRecord): number {
  return compareText(second.recorded_at ?? '', first.recorded_at ?? '') || compareText(second.id, first.id);
}

export function groupsOf(related: readonly RelatedRecord[]): readonly RelatedGroup[] {
  return RELATION_ORDER
    .map((relation) => ({ relation, label: RELATION_LABELS[relation], items: related.filter((item) => item.relation === relation).sort(newestFirst) }))
    .filter((group) => group.items.length > 0);
}
