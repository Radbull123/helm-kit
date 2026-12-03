// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { chipsOf as decisionChips, DECISIONS_ADDRESS } from '../decisions/decisionsView';
import { chipsOf as questionChips, QUESTIONS_ADDRESS } from '../questions/questionsView';
import { reply } from '../record/replyFixtures';
import type { ChipRow } from './facets';
import { readChosen } from './listAddress';

const QUESTIONS = readChosen({}, QUESTIONS_ADDRESS);
const QUESTIONS_CHOOSING_NONE = readChosen({ priority: 'none' }, QUESTIONS_ADDRESS);
const DECISIONS = readChosen({}, DECISIONS_ADDRESS);

function question(status: string, module: string, fields: Readonly<Record<string, unknown>> = {}): RecordReply {
  return reply('question', fields, { status, module });
}

function decision(id: string, status: string, decidedBy?: string): RecordReply {
  return reply('decision', decidedBy === undefined ? {} : { decided_by: decidedBy }, { id, status });
}

function countsIn(rows: readonly ChipRow[], label: string): Readonly<Record<string, number | undefined>> {
  return Object.fromEntries((rows.find((row) => row.label === label)?.chips ?? []).map((chip) => [chip.text, chip.count]));
}

test.each<[string, readonly ChipRow[], string, Readonly<Record<string, number | undefined>>]>([
  ['questions open, partial and answered', questionChips(QUESTIONS, {
    state: [question('open', 'billing'), question('partial', 'billing'), question('answered', 'billing')],
  }, []), 'Show', { open: 2, all: 3 }],
  ['questions of memory\'s modules and of one memory does not list', questionChips(QUESTIONS, {
    module: [question('open', 'billing'), question('open', 'billing'), question('open', 'archive')],
  }, ['billing', 'shipping']), 'Module', { all: undefined, archive: 1, billing: 2, shipping: 0 }],
  ['questions written P1, P7, 2 and with no priority', questionChips(QUESTIONS, {
    priority: [question('open', 'billing', { priority: 'P1' }), question('open', 'billing', { priority: 'P7' }),
      question('open', 'billing', { priority: 2 }), question('open', 'billing')],
  }, []), 'Priority', { all: undefined, P0: 0, P1: 1, P2: 0, P3: 0, none: 3 }],
  ['questions none of which has another priority', questionChips(QUESTIONS, {
    priority: [question('open', 'billing', { priority: 'P1' }), question('open', 'billing', { priority: 'P0' })],
  }, []), 'Priority', { all: undefined, P0: 1, P1: 1, P2: 0, P3: 0 }],
  ['questions holding only P1, with none the chosen priority', questionChips(QUESTIONS_CHOOSING_NONE, {
    priority: [question('open', 'billing', { priority: 'P1' })],
  }, []), 'Priority', { all: undefined, P0: 0, P1: 1, P2: 0, P3: 0, none: 0 }],
  ['questions blocking and not', questionChips(QUESTIONS, {
    blocking: [question('open', 'billing', { blocking: 'true' }), question('open', 'billing', { blocking: 'false' }), question('open', 'billing')],
  }, []), 'Blocks', { any: undefined, 'blocks work': 1 }],
  ['decisions in each state and one in none', decisionChips(DECISIONS, {
    state: [decision('D-L-9001', 'pending-review'), decision('D-P-9001', 'active'), decision('D-L-9002', 'superseded'),
      decision('D-L-9003', 'revoked'), decision('D-L-9004', 'proposed')],
  }), 'Status', { all: 5, 'waiting for approval': 1, active: 1, replaced: 2 }],
  ['decisions by each author', decisionChips(DECISIONS, {
    by: [decision('D-T-9001', 'active', 'human:owner'), decision('D-P-9001', 'active', 'human:product'),
      decision('D-L-9001', 'pending-review', 'lead:billing'), decision('D-L-9004', 'proposed'),
      decision('D-L-9002', 'superseded', 'default:numbering'), decision('D-L-9003', 'revoked', 'inferred:review')],
  }), 'By', { anyone: undefined, owner: 1, product: 1, lead: 2, default: 1, inferred: 1 }],
])('chipsOf__when_the_facet_holds_%s__then_each_chip_counts_the_records_in_its_group', (_case, rows, label, counts) => {
  expect(countsIn(rows, label)).toStrictEqual(counts);
});
