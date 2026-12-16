// What a hover card says about the id it opened for: the record's kind, id, title and a description, or why it says none.
import type { ApiProblem } from '../api/client';
import type { NamedIds, RecordKind, RecordReply } from '../api/resources';
import type { CardTarget } from '../paths';
import { briefText } from '../record/briefOf';
import { KIND_LABELS, textOf, textSectionsOf } from '../record/recordFacts';
import { createdDay, SETTLED_BY } from '../record/recordLabels';
import { oneLine, shownTitle } from '../record/recordTitle';
import { footOf, namedIdsOf, type CardModel } from './cardOf';

export type Glance =
  | { readonly state: 'reading'; readonly target: CardTarget }
  | { readonly state: 'found'; readonly target: CardTarget; readonly card: CardModel }
  | { readonly state: 'missing'; readonly target: CardTarget }
  | { readonly state: 'problem'; readonly target: CardTarget; readonly problem: ApiProblem };

type AcceptanceTarget = Extract<CardTarget, { kind: 'acceptance' }>;
type DescriptionSource = (reply: RecordReply) => string;

const ACCEPTANCE_LABEL = 'Acceptance item';
const ITEM_SEPARATOR = ': ';
const TITLE_SEPARATOR = ' · ';

const section = (name: string): DescriptionSource => (reply) => textSectionsOf(reply).find((shown) => shown.name === name)?.text ?? '';
const firstItem: DescriptionSource = (reply) => (Array.isArray(reply.fields.acceptance) ? textOf(reply.fields.acceptance[0]) : '');
const statement: DescriptionSource = (reply) => reply.statement ?? '';
const evidenceLine: DescriptionSource = (reply) =>
  footOf([textOf(reply.fields.result), textOf(reply.fields.checker), createdDay(reply.recorded_at), textOf(reply.fields.why)]);
const settler: DescriptionSource = (reply) => (reply.settled_by === null ? '' : `${SETTLED_BY} ${reply.settled_by.id}`);
const actionLine: DescriptionSource = (reply) => footOf([reply.status ?? '', settler(reply), createdDay(reply.recorded_at), textOf(reply.fields.why)]);

// Per kind, the first source with text that is not the title is the card's whole description (a first look, not the whole record); a kind added to RecordKind stops vue-tsc until it is named here.
const DESCRIPTION_SOURCES: Readonly<Record<RecordKind, readonly DescriptionSource[]>> = {
  task: [firstItem],
  question: [section('Question'), section('Context')],
  escalation: [section('Question'), section('Recommendation')],
  decision: [statement, section('Why')],
  evidence: [evidenceLine],
  action: [actionLine],
};

function descriptionOf(reply: RecordReply, title: string): string {
  const sources = DESCRIPTION_SOURCES[reply.kind].map((source) => source(reply));
  return sources.find((text) => text.trim() !== '' && oneLine(text) !== oneLine(title)) ?? '';
}

function withMention(named: NamedIds, mention: NamedIds['mentions'][number]): NamedIds {
  return { ...named, mentions: [mention, ...named.mentions] };
}

// A settled action's card links the action that settled it, as itemGlance links the task that holds an item.
function glanceNamed(reply: RecordReply): NamedIds {
  const named = namedIdsOf(reply);
  return reply.settled_by === null ? named : withMention(named, reply.settled_by);
}

// Only a title and a description: a hover card has no context line, chips, foot or priority.
function glanceCard(target: CardTarget, kind: string, title: string, named: CardModel['named'], description: string): CardModel {
  return { kind, id: target.id, target, priority: null, title, named, context: '', chips: [], foot: '', description };
}

function itemGlance(target: AcceptanceTarget, task: RecordReply): Glance {
  const prefix = `${target.id}${ITEM_SEPARATOR}`;
  const items = Array.isArray(task.fields.acceptance) ? task.fields.acceptance.map(textOf) : [];
  const item = items.find((written) => written.startsWith(prefix));
  if (item === undefined) return { state: 'missing', target };
  // The holding task's id leads the title, so it is named among the ids the card links.
  const named = withMention(namedIdsOf(task), { kind: task.kind, id: task.id });
  const title = `In ${task.id}${TITLE_SEPARATOR}${shownTitle(task)}`;
  return { state: 'found', target, card: glanceCard(target, ACCEPTANCE_LABEL, title, named, item.slice(prefix.length)) };
}

export function glanceOf(target: CardTarget, reply: RecordReply | undefined, problem: ApiProblem | undefined): Glance {
  if (problem?.kind === 'not-found') return { state: 'missing', target };
  if (problem !== undefined) return { state: 'problem', target, problem };
  if (reply === undefined) return { state: 'reading', target };
  if (target.kind === 'acceptance') return itemGlance(target, reply);
  const title = shownTitle(reply);
  const card = glanceCard(target, KIND_LABELS[reply.kind], title, glanceNamed(reply), descriptionOf(reply, title));
  return { state: 'found', target, card: { ...card, brief: briefText(reply) } };
}
