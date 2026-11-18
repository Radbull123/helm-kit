// The app's addresses, each value encoded once, so a name with a space or a slash stays one segment or one value.
export function recordPath(recordId: string): string {
  return `/r/${encodeURIComponent(recordId)}`;
}

export function boardPath(module: string): string {
  return `/board/${encodeURIComponent(module)}`;
}

export function questionsPath(module: string): string {
  return `/questions?module=${encodeURIComponent(module)}`;
}
