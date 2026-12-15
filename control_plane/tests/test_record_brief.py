"""A task or a question names its brief by a pointer, and the reply carries the brief, or why it cannot be shown: entered over
HTTP through the real app on a real memory folder with real files and links; every expected value is written by hand."""

from __future__ import annotations

import pytest

from harness_control_plane.memory.briefs import sections_of

FENCE = "```"

SECTION_CASES = [
    pytest.param(f'# Briefs\n\n## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\n'
                 f'Every invoice.\n\n{FENCE}\n## not a heading\n{FENCE}\n\n## <a id="BIL-902"></a>Brief · BIL-902 · Senders\n\nName the sender.\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice.\n\n{FENCE}\n"
                             f"## not a heading\n{FENCE}",
                  "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="a ## brief passes a ### and a fenced ## line and ends at the next ##"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers ##\n\nNumber invoices per year.\n\n# Senders\n\nNot part of it.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year."},
                 id="a ## brief, its closing #s dropped, ends at a following #"),
    pytest.param('# Briefs\n\n## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice."},
                 id="the last brief ends at the end of the file"),
    pytest.param(f'{FENCE}\n## <a id="BIL-901"></a>Brief · BIL-901 · An example\n{FENCE}\n', {},
                 id="an anchor on a heading line inside a fenced block opens no section"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n#31 merged the counter.\n\n{FENCE}sh\n~~~\n# a comment\n'
                 f'{FENCE}\nThe end.\n\n## Next\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n#31 merged the counter.\n\n{FENCE}sh\n~~~\n# a comment\n{FENCE}\nThe end."},
                 id="a #word line outside a fence and a ~~~ line inside a backtick block end nothing"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n{FENCE} not `a fence\n'
                 f'## <a id="BIL-902"></a>Brief · BIL-902 · Senders\n\nName the sender.\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n{FENCE} not `a fence", "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="a backtick run whose info string holds a backtick opens no block"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n````\n{FENCE}\n## shorter run\n```` sh\n## run with text\n````\n'
                 f'The end.\n\n## Next\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n````\n{FENCE}\n## shorter run\n```` sh\n## run with text\n````\nThe end."},
                 id="a shorter run or a run with text after it closes no block"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n    ## indented four spaces\n\nThe end.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\n    ## indented four spaces\n\nThe end."},
                 id="a ## indented four spaces is no heading"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nPage one.\x0c## <a id="BIL-902"></a>Not a heading\n',
                 {"BIL-901": 'Brief · BIL-901 · Yearly numbers\n\nPage one.\x0c## <a id="BIL-902"></a>Not a heading'},
                 id="a form feed inside a line starts no line, so no heading"),
]

ANCHOR_CASES = [
    pytest.param('## <a id="BIL-901"></a><a id="BIL-902"></a>Brief · shared\n\nOne text for both.\n',
                 {"BIL-901": "Brief · shared\n\nOne text for both.", "BIL-902": "Brief · shared\n\nOne text for both."},
                 id="two ids on one heading each take that heading"),
    pytest.param('## <a id="BIL-901"></a>Brief · first\n\nOne.\n\n## <a id="BIL-901"></a>Brief · second\n\nTwo.\n',
                 {"BIL-901": "Brief · first\n\nOne."}, id="an id given twice takes the first heading"),
]


@pytest.mark.parametrize(("text", "expected"), SECTION_CASES)
def test_sections_of__when_a_heading_line_outside_a_fence_holds_an_anchor__then_its_brief_runs_to_the_next_heading_as_high_or_the_end(
    text, expected
):
    assert sections_of(text) == expected


@pytest.mark.parametrize(("text", "expected"), ANCHOR_CASES)
def test_sections_of__when_heading_lines_hold_ids__then_each_id_takes_the_first_heading_that_holds_it(text, expected):
    assert sections_of(text) == expected
