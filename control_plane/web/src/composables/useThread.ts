// A record's history as one list, oldest first, read a page at a time from the newest.
import { useInfiniteQuery, type InfiniteData } from '@tanstack/vue-query';
import { computed } from 'vue';
import type { ApiProblem } from '../api/client';
import { readThreadPage, threadKey, type NamedIds, type RecordCollection, type ThreadPage } from '../api/resources';
import { readOrThrow, retryWhileServerDown } from './useResource';

export function useThread(collection: RecordCollection, id: string) {
  const query = useInfiniteQuery<ThreadPage, ApiProblem, InfiniteData<ThreadPage, string | null>, readonly unknown[], string | null>({
    queryKey: threadKey(collection, id),
    queryFn: ({ pageParam, signal }) => readOrThrow(readThreadPage(id, pageParam, signal)),
    initialPageParam: null,
    getNextPageParam: (page) => page.older,
    retry: retryWhileServerDown,
  });
  const pages = computed(() => query.data.value?.pages ?? []);
  return {
    // The library's next page is the older one, so the pages are shown last first.
    entries: computed(() => [...pages.value].reverse().flatMap((page) => page.entries)),
    total: computed(() => pages.value[0]?.total),
    turn: computed(() => pages.value[0]?.turn),
    named: computed<NamedIds>(() => ({ mentions: pages.value.flatMap((page) => page.mentions), acceptance_mentions: pages.value.flatMap((page) => page.acceptance_mentions) })),
    problem: computed(() => query.error.value ?? undefined),
    hasOlder: computed(() => query.hasNextPage.value),
    loadOlder: () => void query.fetchNextPage(),
  };
}
