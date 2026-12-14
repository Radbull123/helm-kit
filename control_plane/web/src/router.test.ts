import { mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { RouterView } from 'vue-router';
import { ok, OWNER_PLACE, screenSetup, scriptApi, type ScriptedReply } from './owner/screenRuns';
import { reply } from './record/replyFixtures';

const DECISION_ID = 'D-T-9102';
const DECISION = reply('decision', {}, { id: DECISION_ID, status: 'pending-review' });
const NOT_FOUND: ScriptedReply = { status: 404, body: { type: 'about:blank', title: 'Not Found', status: 404 } };

afterEach(() => {
  vi.restoreAllMocks();
});

// The API answers a record asked under another kind's collection with that record (its 308 is pinned in test_record_api.py);
// the page's other reads go unanswered, which leaves the reply part empty.
test.each<[string, string, ScriptedReply, string, string]>([
  ['a record the memory holds', `/reply/${DECISION_ID}`, ok(DECISION), `/decisions/${DECISION_ID}`, DECISION_ID],
  ['an id the memory does not hold', '/reply/D-T-9999', NOT_FOUND, '/questions/D-T-9999', 'Not found'],
])('replyAddress__when_the_old_reply_address_names_%s__then_the_record_s_own_page_opens', async (_case, oldAddress, asQuestion, landsOn, says) => {
  scriptApi({ 'GET /api/questions/{record_id}': asQuestion, 'GET /api/decisions/{record_id}': ok(DECISION) });
  const { router, global } = await screenSetup(oldAddress, OWNER_PLACE);
  const page = mount(RouterView, { global });

  await vi.waitFor(() => expect([router.currentRoute.value.fullPath, page.text().includes(says)]).toEqual([landsOn, true]));
});
