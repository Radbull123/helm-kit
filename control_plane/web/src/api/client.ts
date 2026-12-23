// The one way the front end asks the API: a reply is the value its route names, or one named problem.
import createClient, { type Client } from 'openapi-fetch';
import type { paths } from './types.gen';

const HTTP_SUCCESS_FIRST = 200;
const HTTP_REDIRECT_FIRST = 300;
const HTTP_NOT_FOUND = 404;

export type ApiProblem =
  | { readonly kind: 'not-found' }
  | {
      readonly kind: 'refused';
      readonly status: number;
      readonly reason?: string;
      readonly detail?: string;
      readonly refusal?: string;
      readonly currentStatus?: string;
      readonly reply?: string;
    }
  | { readonly kind: 'server-down' };

export type ReplyResult<Value> = { readonly ok: true; readonly value: Value } | { readonly ok: false; readonly problem: ApiProblem };

// What an openapi-fetch call resolves to.
export interface ReplyOutcome<Value> {
  readonly data?: Value;
  readonly error?: unknown;
  readonly response: Response;
}

export interface ApiClientOptions {
  readonly baseUrl?: string;
  readonly fetch?: (request: Request) => Promise<Response>;
}

export function createApiClient(options: ApiClientOptions = {}): Client<paths> {
  return createClient<paths>({ baseUrl: options.baseUrl ?? '', fetch: options.fetch, credentials: 'same-origin' });
}

export const api = createApiClient();

const SERVER_DOWN: ReplyResult<never> = { ok: false, problem: { kind: 'server-down' } };

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isProblem(body: unknown): body is Readonly<Record<string, unknown>> {
  return isObject(body) && typeof body.status === 'number' && typeof body.title === 'string';
}

// An owner route names the check that refused and, for a refusal of `harness owner`, its own reason: both reach the screen as sent.
// A change also names why memory refused it, and a status move the status the task holds now, so a page can say what moved on.
function refused(status: number, body: Readonly<Record<string, unknown>>): ApiProblem {
  return {
    kind: 'refused',
    status,
    ...(typeof body.reason === 'string' ? { reason: body.reason } : {}),
    ...(typeof body.detail === 'string' ? { detail: body.detail } : {}),
    ...(typeof body.refusal === 'string' ? { refusal: body.refusal } : {}),
    ...(typeof body.current_status === 'string' ? { currentStatus: body.current_status } : {}),
    ...(typeof body.reply === 'string' ? { reply: body.reply } : {}),
  };
}

// The order is the rule: a value, then a missing record, then any other problem; anything else means the server did not answer.
export function readReply<Value>(status: number, body: unknown): ReplyResult<Value> {
  if (status >= HTTP_SUCCESS_FIRST && status < HTTP_REDIRECT_FIRST && isObject(body)) {
    return { ok: true, value: body as Value };  // the route's shape, which the generated types state
  }
  if (!isProblem(body)) return SERVER_DOWN;
  if (status === HTTP_NOT_FOUND) return { ok: false, problem: { kind: 'not-found' } };
  return { ok: false, problem: refused(status, body) };
}

// A rejection is a network error, or openapi-fetch's JSON.parse of a 2xx body that is not JSON.
export function settle<Value>(call: Promise<ReplyOutcome<Value>>): Promise<ReplyResult<Value>> {
  return call.then((outcome) => readReply<Value>(outcome.response.status, outcome.data ?? outcome.error), () => SERVER_DOWN);
}
