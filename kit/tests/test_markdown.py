"""Which lines of a Markdown text are headings and which are code: the one table of the rule doctor and the Control Plane read
a brief by. Every level is written out by hand from CommonMark."""

from __future__ import annotations

import pytest

from harness_core.markdown import heading_levels, split_lines

CODE = None


@pytest.mark.parametrize(
    ("text", "levels"),
    [
        pytest.param("# a\n###### b\n####### c\n##d\n##\n##\te", [1, 6, 0, 0, 2, 2], id="one to six marks, then a blank or the line's end"),
        pytest.param("   ## a\n    ## b", [2, 0], id="a heading is indented at most three spaces"),
        pytest.param(
            "````js\n~~~~\n# a\n```\n# b\n```` x\n# c\n    ````\n# d\n````` \t\n# e", [*[CODE] * 10, 1],
            id="a block ends at a run of its own character, as long, alone on its line",
        ),
        pytest.param("~~a~~\n~~~ a`b\n# a\n~~~\n# b", [0, CODE, CODE, CODE, 1], id="three tildes open a block whatever follows them, two do not"),
        pytest.param("``\n``` a`b\n# a", [0, 0, 1], id="two backticks, or a run with a backtick after it, are inline code"),
        pytest.param("    ```\n# a\n   ```\n# b", [0, 1, CODE, CODE], id="a fence is indented at most three spaces, and an open block runs to the end"),
        pytest.param("# a\r\n# b\r# c\nd\x0c# e\u2028# f", [1, 1, 1, 0], id="a line ends at LF, CR or CRLF and at nothing else"),
    ],
)
def test_heading_levels__when_a_text_is_read_line_by_line__then_each_line_has_the_level_commonmark_gives_it(text, levels):
    assert heading_levels(split_lines(text)) == levels
