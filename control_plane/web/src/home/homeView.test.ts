// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { moduleCounts } from './homeView';

function task(module: string, status: string): RecordReply {
  return reply('task', {}, { module, status });
}

test('moduleCounts__when_two_modules_one_with_a_retired_task_and_one_with_no_question__then_each_counts_its_tasks_per_column_and_its_open_questions', () => {
  const tasks = [task('billing', 'pending'), task('billing', 'in_progress'), task('billing', 'done'), task('billing', 'cancelled'), task('billing', 'retired'),
    task('shipping', 'blocked')];
  const openQuestions = [reply('question', {}, { module: 'billing', status: 'open' }), reply('question', {}, { module: 'billing', status: 'partial' })];
  expect(moduleCounts(['billing', 'shipping'], tasks, openQuestions)).toEqual([
    { module: 'billing', counts: { pending: 1, in_progress: 1, blocked: 0, done: 1 }, openQuestions: 2 },
    { module: 'shipping', counts: { pending: 0, in_progress: 0, blocked: 1, done: 0 }, openQuestions: 0 },
  ]);
});
