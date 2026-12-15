// What a Brief block reads: the brief a record's pointer names, or one sentence on why it cannot be shown, naming the file,
// the anchor and the fix; never an empty block.
import type { RecordReply, UnresolvedBrief } from '../api/resources';

export const BRIEF_LABEL = 'Brief';
const NOTE_START = 'no brief shown: ';

function pointerWords(brief: UnresolvedBrief): string {
  const pointer = brief.anchor === '' ? brief.file : `${brief.file}#${brief.anchor}`;
  return pointer === '' ? 'the empty pointer' : `the pointer ${pointer}`;
}

// One sentence per reason; a reason the API adds stops vue-tsc until it is worded here.
const NOTES: Readonly<Record<UnresolvedBrief['reason'], (brief: UnresolvedBrief, recordId: string) => string>> = {
  elsewhere: (brief, recordId) => (brief.module === ''
    ? `this question's module field does not name one module, so ${pointerWords(brief)} cannot name a domain folder; set module to one folder name under modules/.`
    : `${pointerWords(brief)} does not name this record's brief; write it as modules/${brief.module}/domain/<file>.md#${recordId}.`),
  'no-file': (brief) => `${brief.file} is not a readable file in modules/${brief.module}/domain/, so its anchor ${brief.anchor} cannot be read; write it there as a plain file (INDEX.md and links do not count), or point brief at one that exists.`,
  'no-anchor': (brief) => `${brief.file} has no heading line holding <a id="${brief.anchor}"></a>; put that anchor in the heading line of the brief.`,
  empty: (brief) => `the heading holding <a id="${brief.anchor}"></a> in ${brief.file} has no text; write the brief under that heading.`,
};

/** The Brief block's text: '' when the record carries no brief key, so no block is drawn. */
export function briefText(reply: RecordReply): string {
  const brief = reply.brief;
  if (brief === null) return '';
  if (brief.state === 'shown') return brief.text;
  return `${NOTE_START}${NOTES[brief.reason](brief, reply.id)}`;
}
