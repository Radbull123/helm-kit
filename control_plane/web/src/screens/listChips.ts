// The filter rows of the Questions and Decisions lists: the chips each shows and the list each one links to.
import type { components } from '../api/types.gen';
import type { ListQuery } from '../api/views';
import { filterChip, type FilterGroup } from '../components/filters';

type QuestionsView = components['schemas']['QuestionsView'];
type DecisionsView = components['schemas']['DecisionsView'];
export type QuestionsLink = (changes: Partial<ListQuery<'questions'>>) => string;
export type DecisionsLink = (changes: Partial<ListQuery<'decisions'>>) => string;

const STATES = ['open', 'all'] as const;
const PRIORITIES = ['P0', 'P1', 'P2', 'P3', 'none'] as const;
export const NO_PRIORITY = 'none';
const BLOCKS_WORK = '1';
const STATUSES = [['all', 'all'], ['waiting for approval', 'waiting'], ['active', 'active'], ['replaced', 'replaced']] as const;
const AUTHORS = ['owner', 'product', 'lead', 'default', 'inferred'] as const;

export function questionsGroups(view: QuestionsView, linkTo: QuestionsLink): readonly FilterGroup[] {
  const modules = Object.entries(view.module_counts ?? {});
  // "none" is offered only when some question has no priority or it is the chosen one.
  const priorities = PRIORITIES.filter((name) => name !== NO_PRIORITY || view.priority_counts?.[name] || view.priority === name);
  return [
    { name: 'Show', chips: STATES.map((state) => filterChip(state, linkTo({ state }), view.state === state, view.state_counts?.[state])) },
    { name: 'Module', chips: [filterChip('all', linkTo({ module: '' }), view.module === ''),
      ...modules.map(([name, count]) => filterChip(name, linkTo({ module: name }), view.module === name, count))] },
    { name: 'Priority', chips: [filterChip('all', linkTo({ priority: '' }), view.priority === ''),
      ...priorities.map((name) => filterChip(name, linkTo({ priority: name }), view.priority === name, view.priority_counts?.[name]))] },
    { name: 'Blocks', chips: [filterChip('any', linkTo({ blocking: '' }), !view.blocking),
      filterChip('blocks work', linkTo({ blocking: BLOCKS_WORK }), view.blocking, view.blocking_counts?.yes)] },
  ];
}

export function decisionsGroups(view: DecisionsView, linkTo: DecisionsLink): readonly FilterGroup[] {
  return [
    { name: 'Status', chips: STATUSES.map(([text, status]) => filterChip(text, linkTo({ status }), view.status === status, view.status_counts?.[status])) },
    { name: 'By', chips: [filterChip('anyone', linkTo({ by: '' }), view.by === ''),
      ...AUTHORS.map((author) => filterChip(author, linkTo({ by: author }), view.by === author, view.by_counts?.[author]))] },
  ];
}
