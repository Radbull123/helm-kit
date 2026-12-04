// One card's parts, built from a record: a chip or a foot part more is one line here, and Card.vue draws any of them.
import type { RecordReply, RecordRef } from '../api/resources';
import type { LabelHue } from '../components/looks';
import { isOpenQuestion, isRetired, iterationText, NO_PRIORITY, priorityGroup, RETIRED_ITERATION } from '../lists/recordGroups';
import { recordPath } from '../paths';
import { KIND_LABELS, textOf } from '../record/recordFacts';
import { createdDay, stateOf } from '../record/recordLabels';
import { listedTitle, shownTitle } from '../record/recordTitle';

export type CardChip =
  | { readonly kind: 'pill'; readonly text: string }
  | { readonly kind: 'label'; readonly text: string; readonly hue: LabelHue };

export interface CardModel {
  readonly kind: string;
  readonly id: string;
  readonly to: string;
  readonly priority: string | null;
  readonly title: string;
  readonly mentions: readonly RecordRef[];
  readonly context: string;
  readonly chips: readonly CardChip[];
  readonly foot: string;
}

const FOOT_SEPARATOR = ' · ';
const RETIRED_CHIP: CardChip = { kind: 'pill', text: RETIRED_ITERATION };

function counted(count: number, noun: string): string {
  if (count === 0) return '';
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

/** A card's foot: its parts that say something, joined. */
export function footOf(parts: readonly string[]): string {
  return parts.filter((part) => part !== '').join(FOOT_SEPARATOR);
}

export function taskCard(task: RecordReply): CardModel {
  const priority = priorityGroup(task.fields.priority);  // only P0 to P3 ride in the badge, as the old cards drew it
  const iteration = iterationText(task.fields.iteration);
  const created = createdDay(task.created_at);
  const decisions = task.related.filter((item) => item.relation === 'decisions').length;
  const openQuestions = task.related.filter((item) => item.relation === 'questions' && isOpenQuestion(item)).length;
  return {
    kind: KIND_LABELS.task,
    id: task.id,
    to: recordPath(task),
    priority: priority === NO_PRIORITY ? null : priority,
    title: shownTitle(task),
    mentions: task.mentions,
    context: iteration === null ? '' : `In ${iteration}`,
    chips: [{ kind: 'pill', text: stateOf(task) }, ...(isRetired(task) ? [RETIRED_CHIP] : [])],
    foot: footOf([created === '' ? '' : `Created ${created}`, counted(decisions, 'decision'), counted(openQuestions, 'open question')]),
  };
}

const UNKNOWN_AUTHOR = 'unknown';

export function decisionCard(decision: RecordReply): CardModel {
  const created = createdDay(decision.created_at);
  const question = textOf(decision.fields.question);
  return {
    kind: KIND_LABELS.decision,
    id: decision.id,
    to: recordPath(decision),
    priority: null,
    title: listedTitle(decision),
    mentions: decision.mentions,
    context: `Decided by ${textOf(decision.fields.decided_by) || UNKNOWN_AUTHOR}`,
    chips: [{ kind: 'pill', text: stateOf(decision) }],
    foot: footOf([created === '' ? '' : `Recorded ${created}`, question === '' ? '' : `question ${question}`]),
  };
}
