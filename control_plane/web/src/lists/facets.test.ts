// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { reply } from '../record/replyFixtures';
import { offeredModule } from './facets';

const MEMORY_MODULES = ['billing', 'shipping'];
const NO_MEMORY_MODULES: readonly string[] = [];  // the waiting list offers only the modules its own records have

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
  ['a module a waiting record has', 'billing', NO_MEMORY_MODULES, [questionOf('billing'), questionOf('shipping')], 'billing'],
  ['a module no waiting record has, as a stale link', 'nothing', NO_MEMORY_MODULES, [questionOf('billing')], ''],
  ['a module, the waiting records still loading', 'billing', NO_MEMORY_MODULES, undefined, null],
])('offeredModule__when_the_address_names_%s__then_the_screen_sends_it_only_once_it_is_offered', (_case, written, memoryModules, moduleFacet, sent) => {
  expect(offeredModule(written, memoryModules, moduleFacet)).toBe(sent);
});
