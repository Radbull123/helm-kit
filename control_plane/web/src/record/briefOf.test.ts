// @vitest-environment node
import { expect, test } from 'vitest';
import type { UnresolvedBrief } from '../api/resources';
import { briefText } from './briefOf';
import { reply } from './replyFixtures';

const FILE = 'modules/billing/domain/briefs.md';

function unresolved(reason: UnresolvedBrief['reason'], file: string, anchor: string, module = 'billing'): UnresolvedBrief {
  return { state: 'unresolved', file, anchor, module, reason };
}

test.each<[string, UnresolvedBrief, readonly string[]]>([
  ['another record\'s pointer', unresolved('elsewhere', FILE, 'BIL-9002'), [`${FILE}#BIL-9002`, 'modules/billing/domain/<file>.md#BIL-9001']],
  ['an empty pointer', unresolved('elsewhere', '', ''), ['empty', 'modules/billing/domain/<file>.md#BIL-9001']],
  ['a question with no single module', unresolved('elsewhere', FILE, 'BIL-9001', ''), [`${FILE}#BIL-9001`, 'module field', 'under modules/']],
  ['a missing file', unresolved('no-file', 'modules/billing/domain/absent.md', 'BIL-9001'),
    ['modules/billing/domain/absent.md', 'BIL-9001', 'a plain file', 'INDEX.md and links do not count']],
  ['a file with no anchor', unresolved('no-anchor', FILE, 'BIL-9001'), [FILE, '<a id="BIL-9001"></a>', 'put that anchor in the heading line']],
  ['an empty brief', unresolved('empty', FILE, 'BIL-9001'), [FILE, '<a id="BIL-9001"></a>', 'write the brief under that heading']],
])('briefText__when_the_pointer_cannot_be_resolved_as_%s__then_the_note_names_what_it_points_at', (_case, brief, named) => {
  const note = briefText(reply('task', {}, { id: 'BIL-9001', brief }));

  expect(named.filter((part) => !note.includes(part))).toEqual([]);
});
