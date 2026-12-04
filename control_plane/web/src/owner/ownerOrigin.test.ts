// @vitest-environment node
import { expect, test } from 'vitest';
import { isOwnerHost, ownerOrigin, type PagePlace } from './ownerOrigin';

test.each<[string, PagePlace, string, boolean]>([
  ['127.0.0.1 on the public port', { hostname: '127.0.0.1', port: '18800' }, 'http://helm-cp.localhost:18800', false],
  ['the owner host', { hostname: 'helm-cp.localhost', port: '18800' }, 'http://helm-cp.localhost:18800', true],
  ['localhost on another port', { hostname: 'localhost', port: '5173' }, 'http://helm-cp.localhost:5173', false],
])('ownerOrigin__when_the_page_is_on_%s__then_it_names_the_owner_host_on_the_page_s_port', (_case, place, origin, owner) => {
  expect([ownerOrigin(place), isOwnerHost(place)]).toEqual([origin, owner]);
});
