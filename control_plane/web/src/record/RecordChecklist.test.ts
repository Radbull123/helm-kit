// A task's checklist on its record page, entered through the screens as the app mounts them: the record page, and a hover card's
// read of the same task; the API is answered at fetch itself, so the address each read sends is the one compared.
import { enableAutoUnmount, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { RouterView } from 'vue-router';
import { fakeCardTimers, mountLinks, pointAt } from '../cards/hoverCardRuns';
import { LOOPBACK_PLACE, screenSetup } from '../owner/screenRuns';
import { checklistRow, reply } from './replyFixtures';

const sent = vi.hoisted(() => ({ addresses: [] as string[], answers: new Map<string, unknown>() }));

// The app's one client, made through its own seam against an origin: each GET is answered by its path, and its whole address is kept.
vi.mock('../api/client', async (importOriginal) => {
  const client = await importOriginal<typeof import('../api/client')>();
  return { ...client, api: client.createApiClient({ baseUrl: 'http://localhost', fetch: (request) => {
    const address = new URL(request.url);
    sent.addresses.push(`${address.pathname}${address.search}`);
    const body = sent.answers.get(address.pathname);
    return Promise.resolve(body === undefined ? new Response(null, { status: 404 }) : Response.json(body));
  } }) };
});

const TASK_ID = 'BIL-9701';
const DECISION_ID = 'D-T-9701';
const SETTINGS_PATH = '/api/settings';
const HEAD_REV = 'aa11'.repeat(10);
const OLD_REV = 'bb22'.repeat(10);
const OLDER_REV = 'cc33'.repeat(10);
const PASSED = checklistRow('AC-BIL-1', { state: 'pass', deciding: { kind: 'evidence', id: 'EV-billing-9702', artifact_rev: HEAD_REV, result: 'pass' } });
const FOLDED = checklistRow('AC-BIL-5', { older: [{ kind: 'evidence', id: 'EV-billing-9706', artifact_rev: OLD_REV, result: 'fail' },
  { kind: 'evidence', id: 'EV-billing-9705', artifact_rev: OLDER_REV, result: 'pass' }] });

enableAutoUnmount(afterEach);
beforeEach(() => {
  sent.addresses.length = 0;
  sent.answers.clear();
  sent.answers.set(SETTINGS_PATH, { pr_url_base: null, pr_repo_name: 'invoices' });
  sent.answers.set(`/api/tasks/${TASK_ID}`, reply('task', {}, { id: TASK_ID, checklist: [PASSED, FOLDED] }));
  sent.answers.set(`/api/decisions/${DECISION_ID}`, reply('decision', {}, { id: DECISION_ID }));
  for (const id of [TASK_ID, DECISION_ID]) sent.answers.set(`/api/waiting/decides/${id}`, { decides: false });
});
afterEach(() => {
  vi.useRealTimers();
});

async function openPage(path: string): Promise<VueWrapper> {
  const { global } = await screenSetup(path, LOOPBACK_PLACE);
  return mount(RouterView, { global });
}

// A record's own address has its collection and id; the frame's reads (settings, waiting, access) have one segment, and the
// page's decides read, though shaped like a record's, sits under waiting.
const RECORD_ADDRESS = /^\/api\/(?!waiting\/)[^/]+\/[^/?]+/;

function recordReads(): readonly string[] {
  return sent.addresses.filter((address) => RECORD_ADDRESS.test(address));
}

test('recordChecklist__when_a_task_page_opens__then_each_row_shows_its_item_state_and_deciding_evidence', async () => {
  const page = await openPage(`/tasks/${TASK_ID}`);
  const rows = await vi.waitFor(() => {
    const found = page.findAll('tbody tr');
    expect(found).toHaveLength(2);
    return found;
  });

  expect(rows.map((row) => [row.get('td:first-child').text(), row.get('td:nth-child(2) > *').text(), row.get('td:last-child').text(),
    row.find('td:last-child a').exists() ? row.get('td:last-child a').attributes('href') : null])).toEqual([
    ['pass', PASSED.text, `EV-billing-9702 ${HEAD_REV}`, '/evidence/EV-billing-9702'],
    ['missing', FOLDED.text, '—', null],
  ]);
});

test('recordChecklist__when_an_item_has_older_evidence__then_it_sits_in_a_closed_fold_in_the_server_order_with_revision_and_result', async () => {
  const page = await openPage(`/tasks/${TASK_ID}`);
  const fold = await vi.waitFor(() => page.get('td details'));

  expect([page.findAll('td details').length, fold.attributes('open'), fold.get('summary').text(), fold.findAll('li').map((entry) => entry.text())])
    .toEqual([1, undefined, '2 older', [`EV-billing-9706 ${OLD_REV} fail`, `EV-billing-9705 ${OLDER_REV} pass`]]);
});

test.each<[string, () => Promise<unknown>, string]>([
  ['the task page', () => openPage(`/tasks/${TASK_ID}`), `/api/tasks/${TASK_ID}?checklist=true`],
  ['the decision page', () => openPage(`/decisions/${DECISION_ID}`), `/api/decisions/${DECISION_ID}`],
  ['a hovered task link', async () => {
    fakeCardTimers();
    await pointAt(await mountLinks([{ kind: 'task', id: TASK_ID }]), { kind: 'task', id: TASK_ID });
  }, `/api/tasks/${TASK_ID}`],
])('recordChecklist__when_%s_reads_a_record__then_only_the_task_page_asks_for_its_checklist', async (_case, read, address) => {
  await read();

  await vi.waitFor(() => expect(recordReads()).toEqual([address]));
});
