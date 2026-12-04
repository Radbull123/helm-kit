// What home counts, each module's tasks per board column and its open questions, and what it asks the API for.
import type { DecisionListQuery, QuestionListQuery, RecordSummary } from '../api/resources';
import { BOARD_COLUMNS, type BoardStatus } from '../board/boardView';
import { hrefOf } from '../lists/listAddress';
import { OPEN_QUESTION_STATUSES } from '../lists/recordGroups';
import { QUESTIONS_PATH } from '../paths';

export const NEWEST_DECISIONS = 8;
export const HOME_QUESTIONS: QuestionListQuery = { status: [...OPEN_QUESTION_STATUSES] };
export const HOME_DECISIONS: DecisionListQuery = { sort: '-created', limit: NEWEST_DECISIONS };

export interface ModuleCount {
  readonly module: string;
  readonly counts: Readonly<Record<BoardStatus, number>>;
  readonly openQuestions: number;
}

export function moduleCounts(modules: readonly string[], tasks: readonly RecordSummary[], openQuestions: readonly RecordSummary[]): readonly ModuleCount[] {
  return modules.map((module) => {
    const own = tasks.filter((task) => task.module === module);
    const counts = Object.fromEntries(BOARD_COLUMNS.map((status) => [status, own.filter((task) => task.status === status).length]));
    return { module, counts: counts as Record<BoardStatus, number>, openQuestions: openQuestions.filter((question) => question.module === module).length };
  });
}

export function questionsOfModule(module: string): string {
  return hrefOf(QUESTIONS_PATH, { module });
}
