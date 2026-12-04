// Where the owner acts: the owner host on the port this page was opened on, the one host whose cookie holds the login.
import type { InjectionKey } from 'vue';

export const OWNER_HOST_NAME = 'helm-cp.localhost';
const OWNER_SCHEME = 'http://';

/** The part of the page's address the owner screens read: the app's own `window.location` unless a mount provides another. */
export type PagePlace = Pick<Location, 'hostname' | 'port'>;
export const PAGE_PLACE: InjectionKey<PagePlace> = Symbol('pagePlace');

export function ownerOrigin(place: PagePlace): string {
  return `${OWNER_SCHEME}${OWNER_HOST_NAME}:${place.port}`;
}

export function isOwnerHost(place: PagePlace): boolean {
  return place.hostname === OWNER_HOST_NAME;
}
