// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { offeredModule } from './questionsView';

const MEMORY_MODULES = ['billing', 'shipping'];

function questionOf(module: string): RecordReply {
  return reply('question', {}, { module, status: 'open' });
}

test.each<[string, string, readonly string[] | undefined, readonly RecordReply[] | undefined, string | null]>([
  ['no module', '', undefined, undefined, ''],
  ["one of memory's modules, its questions still loading", 'billing', MEMORY_MODULES, undefined, 'billing'],
  ['a module only its questions name', 'archive', MEMORY_MODULES, [questionOf('archive')], 'archive'],
  ['a module neither names', 'nowhere', MEMORY_MODULES, [questionOf('billing')], ''],
  ['a module memory does not name, its questions still loading', 'nowhere', MEMORY_MODULES, undefined, null],
  ["one of memory's modules, memory still loading", 'billing', undefined, [questionOf('shipping')], null],
])('offeredModule__when_the_address_names_%s__then_the_screen_sends_it_only_once_it_is_offered', (_case, written, memoryModules, moduleFacet, sent) => {
  expect(offeredModule(written, memoryModules, moduleFacet)).toBe(sent);
});
