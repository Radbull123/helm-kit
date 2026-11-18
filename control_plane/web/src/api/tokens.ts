// Record text as the API splits it (views/tokens.py): plain text, ids and PRs, named by the generated types.
import type { components } from './types.gen';

export type TextToken = components['schemas']['TextToken'];
export type IdToken = components['schemas']['IdToken'];
export type PrToken = components['schemas']['PrToken'];
export type Token = TextToken | IdToken | PrToken;
export type RecordKind = IdToken['kind'];
/** The plural each kind's records are served under (/api/<collection>/{id}); paths.ts maps every kind to one. */
export type RecordCollection = 'tasks' | 'questions' | 'decisions' | 'escalations' | 'evidence' | 'actions';

export function isIdToken(token: Token): token is IdToken {
  return 'id' in token;
}

export function isPrToken(token: Token): token is PrToken {
  return 'pr' in token;
}
