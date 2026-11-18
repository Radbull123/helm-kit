// The one way the front end asks the API: every reply is read as an envelope of the built schema, or as a named problem.
import createClient, { type Client } from 'openapi-fetch';
import type { components, paths } from './types.gen';

// The `schema` this front end reads; it moves only together with SCHEMA_VERSION in api/envelope.py.
type SchemaVersion = components['schemas']['ErrorEnvelope']['schema'];
export const BUILT_SCHEMA: SchemaVersion = 2;

const HTTP_SUCCESS_FIRST = 200;
const HTTP_REDIRECT_FIRST = 300;
const HTTP_NOT_FOUND = 404;
const HTTP_METHOD_NOT_ALLOWED = 405;
const HTTP_SERVER_ERROR_FIRST = 500;

export type Meta = components['schemas']['Meta'];

export interface ViewEnvelope {
  readonly schema: number;
  readonly meta: Meta;
  readonly view: unknown;
}

export type ApiError =
  | { readonly kind: 'not-found' }
  | { readonly kind: 'off' }
  | { readonly kind: 'refused'; readonly reason: string }
  | { readonly kind: 'server-down' }
  | { readonly kind: 'stale' };

type Failure = { readonly ok: false; readonly error: ApiError };

export type ApiResult<Envelope extends ViewEnvelope> = { readonly ok: true; readonly envelope: Envelope } | Failure;

export interface ApiClientOptions {
  readonly baseUrl?: string;
  readonly fetch?: (request: Request) => Promise<Response>;
}

// What an openapi-fetch call resolves to.
export interface ReplyOutcome<Envelope> {
  readonly data?: Envelope;
  readonly error?: unknown;
  readonly response: Response;
}

export function createApiClient(options: ApiClientOptions = {}): Client<paths> {
  return createClient<paths>({ baseUrl: options.baseUrl ?? '', fetch: options.fetch, credentials: 'same-origin' });
}

export const api = createApiClient();

const SERVER_DOWN: Failure = { ok: false, error: { kind: 'server-down' } };

function failure(error: ApiError): Failure {
  return { ok: false, error };
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === 'object' && value !== null;
}

function isSuccess(status: number): boolean {
  return status >= HTTP_SUCCESS_FIRST && status < HTTP_REDIRECT_FIRST;
}

// The order is the rule: a body that is no envelope at all, then the schema, then the status.
export function readReply<Envelope extends ViewEnvelope>(status: number, body: unknown): ApiResult<Envelope> {
  if (!isObject(body) || typeof body.schema !== 'number') return SERVER_DOWN;
  if (body.schema !== BUILT_SCHEMA) return failure({ kind: 'stale' });
  if (isSuccess(status) && 'view' in body && isObject(body.meta)) {
    // The checks above are the envelope's own; the view's shape is the route's, which the generated types state.
    return { ok: true, envelope: body as Envelope };
  }
  if (status === HTTP_NOT_FOUND) return failure({ kind: 'not-found' });
  if (status === HTTP_METHOD_NOT_ALLOWED) return failure({ kind: 'off' });  // the typed client sends only the methods the API states, so a 405 is an owner write with no owner key
  if (status >= HTTP_SERVER_ERROR_FIRST) return SERVER_DOWN;
  if (typeof body.error === 'string') return failure({ kind: 'refused', reason: body.error });
  return SERVER_DOWN;
}

// A rejection is a network error, or openapi-fetch's JSON.parse of a 2xx body that is not JSON.
export function settle<Envelope extends ViewEnvelope>(call: Promise<ReplyOutcome<Envelope>>): Promise<ApiResult<Envelope>> {
  return call.then((outcome) => readReply<Envelope>(outcome.response.status, outcome.data ?? outcome.error), () => SERVER_DOWN);
}
