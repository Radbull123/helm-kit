"""The owner key, the typed one-time unlock code and the one login of a launch, as units with the clock passed in."""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME, MIN_KEY_BYTES, OwnerKey, OwnerKeySettings
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, SessionStore
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, UnlockCodes

OWNER_KEY_TEXT = "k" * MIN_KEY_BYTES
OTHER_KEY_TEXT = "o" * MIN_KEY_BYTES
# Two bytes a character, so the key is 32 bytes in 16 characters: the limit is counted in bytes.
MULTI_BYTE_KEY_TEXT = "é" * (MIN_KEY_BYTES // 2)
# The label the CLI derives its proof key with (bin/harness.py), written out here so the server's copy is checked.
CLI_PROOF_CONTRACT_LABEL = b"helm-control-plane/cli-proof/v1"
START = 1_762_700_000.25  # a launch time inside a second, so "minted before the start" has an edge to fall on
CROCKFORD = "[0-9A-HJKMNP-TV-Z]"
CODE_SHAPE = re.compile(rf"^{CROCKFORD}{{4}}-{CROCKFORD}{{4}}-{CROCKFORD}{{4}}-{CROCKFORD}{{4}}$")
CLOCK_SKEW_ALLOWED = 5  # seconds a code may be minted ahead of the reader's clock
LAUNCH_NONCE, OTHER_LAUNCH_NONCE = b"n" * 32, b"m" * 32


def cli_key_of(key_text: str) -> bytes:
    return hmac.new(key_text.encode("utf-8"), CLI_PROOF_CONTRACT_LABEL, hashlib.sha256).digest()


def owner_key(text: str = OWNER_KEY_TEXT) -> OwnerKey:
    key = OwnerKey.from_text(text)
    assert key is not None
    return key


def with_last_character_changed(text: str) -> str:
    return text[:-1] + ("1" if text[-1] != "1" else "2")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A workspace with no owner key in the environment; a case writes its own .env and variable."""
    monkeypatch.delenv(KEY_NAME, raising=False)
    return tmp_path


def write_env_file(workspace: Path, line: str) -> None:
    (workspace / ".env").write_text(f"OTHER_SETTING=1\n# a comment\n{line}\n", encoding="utf-8")


def cli_key_read_from(workspace: Path) -> bytes | None:
    key = OwnerKeySettings.from_workspace(workspace).owner_key()
    return None if key is None else key.derive(CLI_PROOF_LABEL)


@pytest.mark.parametrize(
    "line",
    [f"{KEY_NAME}={OWNER_KEY_TEXT}", f'export {KEY_NAME}="{OWNER_KEY_TEXT}"', f"{KEY_NAME}='{OWNER_KEY_TEXT}'"],
    ids=["bare", "exported and double-quoted", "single-quoted"],
)
def test_owner_key__when_the_env_line_takes_any_of_its_three_forms__then_it_is_the_same_key(workspace, line):
    write_env_file(workspace, line)
    assert cli_key_read_from(workspace) == cli_key_of(OWNER_KEY_TEXT)


@pytest.mark.parametrize(
    ("variable", "expected"),
    [(OWNER_KEY_TEXT, cli_key_of(OWNER_KEY_TEXT)), ("", None)],
    ids=["a key in the variable", "an empty variable"],
)
def test_owner_key__when_the_variable_is_set__then_it_decides_before_the_env_file(workspace, monkeypatch, variable, expected):
    write_env_file(workspace, f"{KEY_NAME}={OTHER_KEY_TEXT}")
    monkeypatch.setenv(KEY_NAME, variable)
    assert cli_key_read_from(workspace) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (f"{KEY_NAME}={'k' * (MIN_KEY_BYTES - 1)}", None),
        (f"{KEY_NAME}={MULTI_BYTE_KEY_TEXT}", cli_key_of(MULTI_BYTE_KEY_TEXT)),
        (f"{KEY_NAME.lower()}={OWNER_KEY_TEXT}", None),
        (None, None),
    ],
    ids=["31 bytes", "32 bytes in 16 characters", "the name in lower case", "no .env at all"],
)
def test_owner_key__when_the_env_file_holds_no_32_byte_key_under_its_exact_name__then_there_is_none(workspace, line, expected):
    if line is not None:
        write_env_file(workspace, line)
    assert cli_key_read_from(workspace) == expected


def test_owner_key__when_its_holders_are_shown__then_no_text_shows_the_key(workspace):
    write_env_file(workspace, f"{KEY_NAME}={OWNER_KEY_TEXT}")
    settings = OwnerKeySettings.from_workspace(workspace)
    key = settings.owner_key()
    launch_keys = owner_key().for_launch(LAUNCH_NONCE)
    shown = repr(settings) + str(settings) + repr(key) + str(key) + repr(launch_keys)
    assert key is not None
    assert OWNER_KEY_TEXT not in shown
    assert launch_keys.session.hex() not in shown and repr(launch_keys.session) not in shown


def test_cli_proof_key__when_derived__then_it_is_the_key_the_cli_derives_with_the_contract_label():
    assert owner_key().derive(CLI_PROOF_LABEL) == cli_key_of(OWNER_KEY_TEXT)


def test_launch_keys__when_derived__then_each_launch_and_each_purpose_gets_its_own():
    first, second = owner_key().for_launch(LAUNCH_NONCE), owner_key().for_launch(OTHER_LAUNCH_NONCE)
    keys = [first.session, first.csrf, first.confirm, second.session, second.csrf, second.confirm]
    assert len(set(keys)) == len(keys)


def test_unlock_code__when_minted__then_it_is_four_groups_of_four_crockford_characters():
    assert CODE_SHAPE.fullmatch(UnlockCodes(owner_key()).mint(START))


def as_typed_with_letters_for_digits(code: str) -> str:
    typed = code.replace("0", "O").replace("1", "I")
    assert typed != code, "the code minted at START holds no 0 or 1, so this case would change nothing"
    return typed


@pytest.mark.parametrize(
    ("typed", "reading_key", "seconds_after_mint", "verdict"),
    [
        pytest.param(str, OWNER_KEY_TEXT, 10, "valid", id="as printed"),
        pytest.param(str.lower, OWNER_KEY_TEXT, 10, "valid", id="lower case"),
        pytest.param(lambda code: code.replace("-", ""), OWNER_KEY_TEXT, 10, "valid", id="without dashes"),
        pytest.param(lambda code: code.replace("-", " "), OWNER_KEY_TEXT, 10, "valid", id="spaces for dashes"),
        pytest.param(as_typed_with_letters_for_digits, OWNER_KEY_TEXT, 10, "valid", id="O and I for 0 and 1"),
        pytest.param(str, OWNER_KEY_TEXT, CODE_LIFETIME_SECONDS, "valid", id="at its last second"),
        pytest.param(str, OWNER_KEY_TEXT, CODE_LIFETIME_SECONDS + 1, "expired", id="a second past its lifetime"),
        pytest.param(str, OWNER_KEY_TEXT, -CLOCK_SKEW_ALLOWED, "valid", id="minted as far ahead as the skew allows"),
        pytest.param(str, OWNER_KEY_TEXT, -CLOCK_SKEW_ALLOWED - 1, "expired", id="minted further ahead"),
        pytest.param(str, OTHER_KEY_TEXT, 10, "forged", id="read with another key"),
        pytest.param(with_last_character_changed, OWNER_KEY_TEXT, 10, "forged", id="one character changed"),
        pytest.param(lambda code: code[:-1], OWNER_KEY_TEXT, 10, "malformed", id="a character short"),
        pytest.param(lambda code: code + "A", OWNER_KEY_TEXT, 10, "malformed", id="a character long"),
        pytest.param(lambda code: code[:-1] + "U", OWNER_KEY_TEXT, 10, "malformed", id="a letter outside the alphabet"),
        pytest.param(lambda code: "", OWNER_KEY_TEXT, 10, "malformed", id="empty"),
        pytest.param(lambda code: "v1.123.abc", OWNER_KEY_TEXT, 10, "malformed", id="another token's shape"),
    ],
)
def test_unlock_code__when_read__then_it_gets_one_verdict(
    typed: Callable[[str], str], reading_key: str, seconds_after_mint: int, verdict: str
):
    code = UnlockCodes(owner_key()).mint(START)
    reading = UnlockCodes(owner_key(reading_key)).read(typed(code), START + seconds_after_mint)
    assert reading.verdict == verdict



@pytest.fixture
def codes() -> UnlockCodes:
    return UnlockCodes(owner_key())


@pytest.fixture
def store() -> SessionStore:
    return SessionStore(owner_key().for_launch(LAUNCH_NONCE).session, started_at=START)


def unlock(store: SessionStore, codes: UnlockCodes, code: str, at: float) -> str:
    return store.unlock(codes.read(code, at), at).result


def test_session_store__when_the_first_valid_code_is_typed__then_its_login_has_a_cookie_that_finds_it(store, codes):
    outcome = store.unlock(codes.read(codes.mint(START + 5), START + 6), START + 6)
    assert outcome.result == "granted"
    assert outcome.session is not None
    assert store.find(store.cookie_value(outcome.session), START + 7) == outcome.session


def test_session_store__when_a_second_code_comes_while_a_login_is_active__then_it_is_refused_and_spent(store, codes):
    assert unlock(store, codes, codes.mint(START + 5), START + 6) == "granted"
    second = codes.mint(START + 8)

    assert unlock(store, codes, second, START + 9) == "login-active"

    store.end(store.active.session_id)
    assert unlock(store, codes, second, START + 10) == "used"
    assert unlock(store, codes, codes.mint(START + 11), START + 12) == "granted"


@pytest.mark.parametrize(
    ("seconds_after_mint", "result"),
    [(2, "used"), (CODE_LIFETIME_SECONDS, "used"), (CODE_LIFETIME_SECONDS + 0.5, "used"), (CODE_LIFETIME_SECONDS + 1, "expired")],
    ids=["right after", "at its last second", "inside its last second", "a second past its lifetime"],
)
def test_session_store__when_a_used_code_is_typed_again__then_it_stays_used_for_as_long_as_it_reads_valid(
    store, codes, seconds_after_mint, result
):
    minted = int(START) + 5
    code = codes.mint(minted)
    first = store.unlock(codes.read(code, minted + 1), minted + 1)
    store.end(first.session.session_id)

    assert unlock(store, codes, code, minted + seconds_after_mint) == result


@pytest.mark.parametrize("minted", [START - 1, START], ids=["a second before the start", "in the second the server started"])
def test_session_store__when_a_code_was_minted_before_the_server_started__then_it_is_expired(store, codes, minted):
    assert unlock(store, codes, codes.mint(minted), START + 1) == "expired"


@pytest.mark.parametrize(
    ("reading_key", "typed", "result"),
    [(OWNER_KEY_TEXT, "nope", "malformed"), (OTHER_KEY_TEXT, None, "forged")],
    ids=["malformed", "forged"],
)
def test_session_store__when_a_code_does_not_read_valid__then_no_login_is_made(store, codes, reading_key, typed, result):
    reading = UnlockCodes(owner_key(reading_key)).read(typed or codes.mint(START + 2), START + 2)
    assert store.unlock(reading, START + 2).result == result
    assert store.active is None


def test_session_store__when_twelve_hours_have_passed__then_the_login_ends(store, codes):
    granted_at = START + 5
    outcome = store.unlock(codes.read(codes.mint(granted_at), granted_at), granted_at)
    cookie = store.cookie_value(outcome.session)

    assert store.find(cookie, granted_at + LOGIN_MAX_SECONDS - 1) == outcome.session
    assert store.find(cookie, granted_at + LOGIN_MAX_SECONDS) is None
    later = granted_at + LOGIN_MAX_SECONDS + 1
    assert unlock(store, codes, codes.mint(later), later) == "granted"


def test_session_store__when_a_cookie_was_not_issued_by_this_launch__then_it_finds_nothing(store, codes):
    outcome = store.unlock(codes.read(codes.mint(START + 5), START + 5), START + 5)
    cookie = store.cookie_value(outcome.session)
    other_launch = SessionStore(owner_key().for_launch(OTHER_LAUNCH_NONCE).session, started_at=START)
    session_id = cookie.rpartition(".")[0]
    not_issued = [with_last_character_changed(cookie), "x", "", session_id, other_launch.cookie_value(outcome.session)]

    assert [store.find(bad, START + 6) for bad in not_issued] == [None] * len(not_issued)
    assert other_launch.find(cookie, START + 6) is None
