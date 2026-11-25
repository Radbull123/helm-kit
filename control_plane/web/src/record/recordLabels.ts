// What a record's meta row shows besides its id: its labels, its state pill and its created day, read from its fields as written.
import type { RecordSummary } from '../api/resources';
import type { LabelHue } from '../components/looks';
import { textOf } from './recordFacts';

export interface RecordLabel {
  readonly text: string;
  readonly hue: LabelHue;
}

const BLOCKS_WRITTEN = 'true';  // front matter is read as text, so `blocking: true` arrives as the string
const BLOCKS_LABEL: RecordLabel = { text: 'blocks', hue: 'red' };
const TAG_SEPARATOR = ',';
const ZONED_TIMESTAMP = /(?:Z|[+-]\d{2}:\d{2})$/;
const DATE_PREFIX = /^(\d{4}-\d{2}-\d{2})/;
const ISO_DAY_LENGTH = 10;

function tagsOf(value: unknown): readonly string[] {
  const written = Array.isArray(value) ? value.map(textOf) : textOf(value).split(TAG_SEPARATOR);
  return written.map((tag) => tag.trim()).filter((tag) => tag !== '');
}

export function labelsOf(summary: RecordSummary): readonly RecordLabel[] {
  const blocks = summary.fields.blocking === BLOCKS_WRITTEN ? [BLOCKS_LABEL] : [];
  return [...blocks, ...tagsOf(summary.fields.tags).map((text): RecordLabel => ({ text, hue: 'plain' }))];
}

export function stateOf(summary: RecordSummary): string {
  return summary.status ?? textOf(summary.fields.result);
}

// Main's created_date: a zoned timestamp's UTC day, else the date the text starts with, else nothing.
export function createdDay(createdAt: string | null): string {
  if (createdAt === null) return '';
  if (ZONED_TIMESTAMP.test(createdAt)) {
    const moment = new Date(createdAt);
    return Number.isNaN(moment.getTime()) ? '' : moment.toISOString().slice(0, ISO_DAY_LENGTH);
  }
  return DATE_PREFIX.exec(createdAt)?.[1] ?? '';
}
