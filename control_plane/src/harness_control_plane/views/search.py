"""Search: an id typed in any usual case goes straight to its record; any other words list the records whose title holds them."""

from __future__ import annotations

from pydantic import Field

from harness_control_plane.models import FrozenModel, ListQuery
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.summary import Summary, summary_of
from harness_control_plane.views.tokens import IdToken

SEARCH_LIMIT = 100


class SearchQuery(ListQuery):
    words: str = Field("", alias="q")


class SearchView(FrozenModel):
    go_to: IdToken | None
    hits: list[Summary]


def search_view(snapshot: Snapshot, query: SearchQuery) -> SearchView:
    repository = snapshot.repository
    wanted = query.words.strip()
    spellings = (wanted, wanted.upper(), wanted[:2].upper() + wanted[2:].lower())
    for spelling in spellings:
        found = repository.get(spelling)
        if found is not None:
            return SearchView(go_to=IdToken(id=found.id, kind=found.kind), hits=[])
    needle = wanted.lower()
    hits = [summary_of(item) for item in repository.all_records() if needle and needle in item.title.lower()][:SEARCH_LIMIT]
    return SearchView(go_to=None, hits=hits)
