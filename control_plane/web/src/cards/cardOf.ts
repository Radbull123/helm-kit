// One card's parts, built from a record: a chip or a foot part more is one line here, and Card.vue draws any of them.
import type { NamedIds, RecordReply, RecordSummary } from '../api/resources';
import type { LabelHue } from '../components/looks';
import { isOpenQuestion, isRetired, iterationText, NO_PRIORITY, priorityGroup, RETIRED_STATE } from '../lists/recordGroups';
import type { CardTarget } from '../paths';
import { KIND_LABELS, textOf } from '../record/recordFacts';
import { createdDay, labelsOf, retiredLine, stateOf } from '../record/recordLabels';
import { listedTitle, shownTitle } from '../record/recordTitle';

export type CardChip =
  | { readonly kind: 'pill'; readonly text: string }
  | { readonly kind: 'label'; readonly text: string; readonly hue: LabelHue };

export interface CardModel {
  readonly kind: string;
  readonly id: string;
  readonly target: CardTarget;
  readonly priority: string | null;
  readonly title: string;
  readonly named: NamedIds;
  readonly context: string;
  readonly chips: readonly CardChip[];
  readonly foot: string;
  /** A hover card's description, whole; a board or list card has none. */
  readonly description?: string;
}

const FOOT_SEPARATOR = ' · ';
const RETIRED_CHIP: CardChip = { kind: 'pill', text: RETIRED_STATE };

function retiredChips(record: RecordSummary): readonly CardChip[] {
  return isRetired(record) ? [RETIRED_CHIP] : [];
}

/** The mark line a retired record's foot leads with; nothing for a live one. */
function retiredLead(record: RecordSummary): string {
  return isRetired(record) ? retiredLine(record.fields) : '';
}

/** The record's own chips (blocks, severity, labels or tags), as its record page shows them. */
function labelChips(record: RecordSummary): readonly CardChip[] {
  return labelsOf(record).map((label): CardChip => ({ kind: 'label', ...label }));
}

function counted(count: number, noun: string): string {
  if (count === 0) return '';
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

/** A card's foot: its parts that say something, joined. */
export function footOf(parts: readonly string[]): string {
  return parts.filter((part) => part !== '').join(FOOT_SEPARATOR);
}

/** The ids a card's text links, taken from its record's reply. */
export function namedIdsOf(reply: NamedIds): NamedIds {
  return { mentions: reply.mentions, acceptance_mentions: reply.acceptance_mentions };
}

export function taskCard(task: RecordReply): CardModel {
  const priority = priorityGroup(task.fields.priority);  // only P0 to P3 ride in the badge, as the old cards drew it
  const iteration = iterationText(task.fields.iteration);
  const created = createdDay(task.created_at);
  const live = task.related.filter((item) => !isRetired(item));
  const decisions = live.filter((item) => item.relation === 'decisions').length;
  const openQuestions = live.filter((item) => item.relation === 'questions' && isOpenQuestion(item)).length;
  return {
    kind: KIND_LABELS.task,
    id: task.id,
    target: { kind: task.kind, id: task.id },
    priority: priority === NO_PRIORITY ? null : priority,
    title: shownTitle(task),
    named: namedIdsOf(task),
    context: iteration === null ? '' : `In ${iteration}`,
    chips: [{ kind: 'pill', text: stateOf(task) }, ...retiredChips(task), ...labelChips(task)],
    foot: footOf([retiredLead(task), created === '' ? '' : `Created ${created}`, counted(decisions, 'decision'), counted(openQuestions, 'open question')]),
  };
}

const UNKNOWN_AUTHOR = 'unknown';

export function decisionCard(decision: RecordReply): CardModel {
  const created = createdDay(decision.created_at);
  const question = textOf(decision.fields.question);
  return {
    kind: KIND_LABELS.decision,
    id: decision.id,
    target: { kind: decision.kind, id: decision.id },
    priority: null,
    title: listedTitle(decision),
    named: namedIdsOf(decision),
    context: `Decided by ${textOf(decision.fields.decided_by) || UNKNOWN_AUTHOR}`,
    chips: [{ kind: 'pill', text: stateOf(decision) }, ...retiredChips(decision), ...labelChips(decision)],
    foot: footOf([retiredLead(decision), created === '' ? '' : `Recorded ${created}`, question === '' ? '' : `question ${question}`]),
  };
}
