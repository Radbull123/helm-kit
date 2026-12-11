// @vitest-environment node
import { expect, test } from 'vitest';
import type { RecordReply } from '../api/resources';
import { boardToolbar, BOARD_ADDRESS } from '../board/boardView';
import { chipsOf as decisionChips, DECISIONS_ADDRESS } from '../decisions/decisionsView';
import { chipsOf as questionChips, QUESTIONS_ADDRESS } from '../questions/questionsView';
import { searchChips, SEARCH_ADDRESS } from '../search/searchView';
import { reply } from '../record/replyFixtures';
import { chipsOf as waitingChips, WAITING_ADDRESS } from '../waiting/waitingView';
import { entry } from '../waiting/waitingFixtures';
import { labelRow, type ChipRow } from './facets';
import { readChosen, SWITCH_ON } from './listAddress';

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

const LABEL_HREF = (label: string): string => (label === '' ? '/q' : `/q?label=${label}`);

test.each<[string, readonly RecordReply[] | undefined, readonly (readonly [string, number | undefined])[] | null]>([
  ['labels and tags of four records', [
    reply('task', { labels: ['oauth2', 'billing'] }),
    reply('question', { tags: ['Owner', 'zone:security', 'oauth2'] }),
    reply('decision', { tags: 'owner, owner' }),
    reply('task', { labels: ['oauth2', 'archive'] }),
  ], [['all', undefined], ['oauth2', 3], ['owner', 2], ['archive', 1], ['billing', 1]]],
  ['no label anywhere and none chosen', [reply('task', {}), reply('question', {})], null],
  ['the read still loading and none chosen', undefined, null],
])('labelRow__when_the_records_hold_%s__then_each_label_is_counted_once_per_record_most_used_first_then_by_name', (_case, records, chips) => {
  const row = labelRow('', records, LABEL_HREF);
  expect(row === null ? null : row.chips.map((chip) => [chip.text, chip.count])).toEqual(chips);
});

test.each<[string, readonly RecordReply[] | undefined, ChipRow]>([
  ['carried by one record', [reply('task', { labels: ['oauth2'] })], { label: 'Label', chips: [
    { text: 'all', href: '/q', active: false, count: undefined }, { text: 'oauth2', href: '/q?label=oauth2', active: true, count: 1 }] }],
  ['carried by none', [reply('question', { tags: ['billing'] })], { label: 'Label', chips: [
    { text: 'all', href: '/q', active: false, count: undefined }, { text: 'billing', href: '/q?label=billing', active: false, count: 1 },
    { text: 'oauth2', href: '/q?label=oauth2', active: true, count: 0 }] }],
  ['while the read is loading', undefined, { label: 'Label', chips: [
    { text: 'all', href: '/q', active: false, count: undefined }, { text: 'oauth2', href: '/q?label=oauth2', active: true, count: undefined }] }],
])('labelRow__when_the_chosen_label_is_%s__then_it_is_offered_active', (_case, records, row) => {
  expect(labelRow('oauth2', records, LABEL_HREF)).toEqual(row);
});

const LABELLED_TASK = reply('task', { labels: ['oauth2'] });
test.each<[string, readonly ChipRow[], readonly (readonly [string, string])[]]>([
  ['questions with a module', questionChips(readChosen({ module: 'billing', label: 'oauth2' }, QUESTIONS_ADDRESS), { label: [question('open', 'billing', { tags: ['oauth2'] })] }, ['billing']),
    [['all', '/questions?module=billing'], ['oauth2', '/questions?module=billing&label=oauth2']]],
  ['decisions with an author', decisionChips(readChosen({ by: 'lead', label: 'oauth2' }, DECISIONS_ADDRESS), { label: [reply('decision', { tags: ['oauth2'] })] }),
    [['all', '/decisions?by=lead'], ['oauth2', '/decisions?by=lead&label=oauth2']]],
  ['a board with a status', boardToolbar('billing', readChosen({ status: 'blocked', label: 'oauth2' }, BOARD_ADDRESS), undefined, [LABELLED_TASK]),
    [['all', '/modules/billing/board?status=blocked'], ['oauth2', '/modules/billing/board?status=blocked&label=oauth2']]],
  ['waiting with a priority', waitingChips(readChosen({ priority: 'P1', label: 'oauth2' }, WAITING_ADDRESS), { label: [entry('owner-question', reply('question', { tags: ['oauth2'] }))] }),
    [['all', '/waiting?priority=P1'], ['oauth2', '/waiting?priority=P1&label=oauth2']]],
])('chipsOf__when_a_label_is_chosen_beside_another_filter_on_%s__then_the_label_row_s_chips_change_only_the_label', (_case, rows, hrefs) => {
  expect(rows.find((row) => row.label === 'Label')?.chips.map((chip) => [chip.text, chip.href])).toEqual(hrefs);
});

test.each<[string, readonly ChipRow[], string]>([
  ['a board with the switch on and a status', boardToolbar('billing', readChosen({ status: 'blocked', retired: SWITCH_ON }, BOARD_ADDRESS), undefined, undefined),
    '/modules/billing/board?status=blocked'],
  ['questions with a label', questionChips(readChosen({ label: 'oauth2' }, QUESTIONS_ADDRESS), {}, []), '/questions?retired=1&label=oauth2'],
  ['decisions with words', decisionChips(readChosen({ q: 'fax' }, DECISIONS_ADDRESS), {}), '/decisions?q=fax&retired=1'],
  ['waiting with a priority and an opened item', waitingChips(readChosen({ priority: 'P1', open: 'Q-x' }, WAITING_ADDRESS), {}),
    '/waiting?priority=P1&retired=1'],
  ['search with words', searchChips(readChosen({ q: 'fax' }, SEARCH_ADDRESS)), '/search?q=fax&retired=1'],
])('retiredRow__when_%s__then_its_chip_links_to_the_same_address_with_only_the_switch_flipped', (_case, rows, href) => {
  expect(rows.find((row) => row.label === 'Retired')?.chips.map((chip) => [chip.text, chip.href])).toEqual([['show retired', href]]);
});
