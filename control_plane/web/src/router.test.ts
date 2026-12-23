import { mount } from '@vue/test-utils';
import { afterEach, expect, test, vi } from 'vitest';
import { RouterView } from 'vue-router';
import { ok, OWNER_PLACE, screenSetup, scriptApi } from './owner/screenRuns';
import { reply } from './record/replyFixtures';

const DECISION_ID = 'D-T-9102';
const DECISION = reply('decision', {}, { id: DECISION_ID, status: 'pending-review' });

afterEach(() => {
  vi.restoreAllMocks();
});

// The API answers a record asked under another kind's collection with that record (its 308 is pinned in test_record_api.py);
// the page's other reads go unanswered, which leaves the reply part empty.
test('replyAddress__when_the_old_reply_address_names_a_record__then_the_record_s_own_page_opens', async () => {
  scriptApi({ 'GET /api/questions/{record_id}': ok(DECISION), 'GET /api/decisions/{record_id}': ok(DECISION) });
  const { router, global } = await screenSetup(`/reply/${DECISION_ID}`, OWNER_PLACE);
  const page = mount(RouterView, { global });

  await vi.waitFor(() => expect([router.currentRoute.value.fullPath, page.text().includes(DECISION_ID)]).toEqual([`/decisions/${DECISION_ID}`, true]));
});
