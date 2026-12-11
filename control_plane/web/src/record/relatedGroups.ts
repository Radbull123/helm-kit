// A record's related records, grouped by relation in main's order, newest first within a group.
import type { RelatedRecord } from '../api/resources';
import { isRetired } from '../lists/recordGroups';

type Relation = RelatedRecord['relation'];

export interface RelatedGroup {
  readonly relation: Relation;
  readonly label: string;
  readonly items: readonly RelatedRecord[];
}

// Main's group order is this table's order; it names every relation, so none can be left out of the groups.
const RELATION_LABELS = {
  tasks: 'Tasks', questions: 'Questions', decisions: 'Decisions', escalations: 'Escalations', evidence: 'Evidence',
  actions: 'Actions (external steps)', mentioned_in: 'Mentioned in',
} as const satisfies Record<Relation, string>;
const RELATION_ORDER = Object.keys(RELATION_LABELS) as readonly Relation[];

// UTF-16 order, the same as Python's for ASCII ids and times, so they sort as main sorted them.
function compareText(first: string, second: string): number {
  if (first === second) return 0;
  return first < second ? -1 : 1;
}

function newestFirst(first: RelatedRecord, second: RelatedRecord): number {
  return compareText(second.recorded_at ?? '', first.recorded_at ?? '') || compareText(second.id, first.id);
}

export function groupsOf(related: readonly RelatedRecord[], showRetired = false): readonly RelatedGroup[] {
  const shown = showRetired ? related : related.filter((item) => !isRetired(item));
  return RELATION_ORDER
    .map((relation) => ({ relation, label: RELATION_LABELS[relation], items: shown.filter((item) => item.relation === relation).sort(newestFirst) }))
    .filter((group) => group.items.length > 0);
}
