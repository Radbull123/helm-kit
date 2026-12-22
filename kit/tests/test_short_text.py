"""The bottom-line shape rule, on its own: what fits, and the one refusal sentence for what does not.

The rule is pure, so it is tested here without starting the CLI; the doors that use it are tested in
test_bottom_line.py.
"""

from __future__ import annotations

import pytest

from harness_core.short_text import BOTTOM_LINE_RULE, fitted_short_text, short_text_problem


@pytest.mark.parametrize(
    ("text", "required"),
    [
        pytest.param("x" * 300, True, id="exactly 300 characters"),
        pytest.param("x" * 149 + "\n\n\n" + "y" * 150, True, id="300 characters once the line breaks fold"),
        pytest.param("One. Two. Three.", True, id="three sentences"),
        pytest.param("No end mark here", True, id="no end mark"),
        pytest.param("Ships 1.5. Then v1.8. Then D-T-0215.md lands.", True, id="dots inside words are no ends"),
        pytest.param('He said "stop." Then left.', True, id="an end inside closing quotes"),
        pytest.param("Рахунки йдуть щомісяця, а не щотижня.", True, id="another script"),
        pytest.param("1. Ship it. B. Test it. Then tag it.", True, id="list markers at the start and inside end no sentence"),
        pytest.param("A. Ship it. 2. Test it. Then tag it.", True, id="a capital and a digit marker the other way round"),
        pytest.param(None, False, id="absent where none is required"),
    ],
)
def test_short_text_problem__when_the_text_fits_the_bottom_line_rule__then_there_is_none(text, required):
    assert short_text_problem(text, BOTTOM_LINE_RULE, required=required) is None


@pytest.mark.parametrize(
    ("text", "named"),
    [
        pytest.param("x" * 301, ["--bottom-line is 301 characters", "at most 300 characters"], id="301 characters"),
        pytest.param("One. Two. Three. Four.", ["--bottom-line has 4 sentences", "1 to 3 sentences"], id="four sentences"),
        pytest.param(
            "One, e.g. this. Two. Three.", ["--bottom-line has 4 sentences", "a sentence ends at . ! or ? before a space"],
            id="an abbreviation ends a sentence",
        ),
        pytest.param("", ["--bottom-line is empty", "1 to 3 sentences"], id="empty"),
        pytest.param(" \n\t ", ["--bottom-line is empty", "1 to 3 sentences"], id="whitespace only"),
        pytest.param("...", ["--bottom-line has no words", "1 to 3 sentences"], id="no words"),
        pytest.param(None, ["--bottom-line is missing", "writes a new record", "at most 300 characters"], id="absent where one is required"),
    ],
)
def test_short_text_problem__when_the_text_is_outside_the_rule__then_the_one_sentence_names_what_is_wrong_and_the_limit(text, named):
    problem = short_text_problem(text, BOTTOM_LINE_RULE, required=True)

    assert problem is not None and all(part in problem for part in named), problem


@pytest.mark.parametrize(
    ("lead", "words", "expected"),
    [
        pytest.param("Anna answered: ", "Start at 2019.", "Anna answered: Start at 2019.", id="short text kept whole"),
        pytest.param("Anna answered: ", "Yes. :)", "Anna answered: Yes. :)", id="a piece with no letter or digit is kept"),
        pytest.param("", "One. Two. Three. Four. Five.", "One. Two. Three. …", id="five sentences keep three and are marked as cut"),
        pytest.param("", "First. Second. " + "x" * 290 + ". Fourth.", "First. Second. …", id="the third crosses 300"),
        pytest.param(
            "Anna answered: ", "No. Only if " + " ".join(["ledger"] * 60) + ".", "Anna answered: No. …",
            id="a dropped condition is marked",
        ),
        pytest.param("", "x" * 297 + ". No.", "x" * 297 + ". …", id="the mark still fits at exactly 300"),
        pytest.param("", "x" * 298 + ". No.", "x" * 298 + ".…", id="no room for a spaced mark after the first sentence"),
        pytest.param(
            "Anna answered: ", " ".join(["ledger"] * 300) + ".", "Anna answered: " + " ".join(["ledger"] * 40) + "…",
            id="one 2000-character sentence is cut at a word",
        ),
        pytest.param(
            "Anna chose option A: ", " ".join(["ledger"] * 46), "Anna chose option A: " + " ".join(["ledger"] * 39) + "…",
            id="a 321-character option keeps its own words after the lead",
        ),
        pytest.param(
            "Anna answered: ", "x" * 400, "Anna answered: " + "x" * 284 + "…",
            id="a single 400-character word is cut inside it, never down to the lead",
        ),
        pytest.param(
            "Anna answered: ", "1. " + " ".join(["ledger"] * 60) + ".", "Anna answered: 1. " + " ".join(["ledger"] * 40) + "…",
            id="a list marker before a long item is no sentence of its own",
        ),
        pytest.param(
            "Anna answered: ", "1. Monthly invoices\n2. Yes\n3. No", "Anna answered: 1. Monthly invoices 2. Yes 3. No",
            id="a short numbered list is kept whole",
        ),
        pytest.param(
            "Anna answered: ", "A. Monthly invoices\nB. Yes\nC. No", "Anna answered: A. Monthly invoices B. Yes C. No",
            id="a short lettered list is kept whole",
        ),
        pytest.param(
            "Anna answered: ", "А. Так\nБ. Ні\nВ. Щомісяця\nГ. Ні", "Anna answered: А. Так Б. Ні В. Щомісяця Г. Ні",
            id="a short Cyrillic lettered list is kept whole",
        ),
    ],
)
def test_fitted_short_text__when_the_owners_words_are_fitted_after_a_lead__then_words_beyond_the_lead_remain_and_the_rule_holds(lead, words, expected):
    fitted = fitted_short_text(lead, words, BOTTOM_LINE_RULE)

    assert fitted == expected
    assert short_text_problem(fitted, BOTTOM_LINE_RULE, required=True) is None
