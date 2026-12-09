"""The one-time unlock code the owner types: its issue time and a MAC over it, in Crockford base32, so the server needs no shared state."""

from __future__ import annotations

import hmac
from typing import Literal

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import UNLOCK_LABEL, OwnerKey, keyed_digest

CodeVerdict = Literal["valid", "malformed", "forged", "expired"]

CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CROCKFORD_ALIASES = str.maketrans({"I": "1", "L": "1", "O": "0"})
TYPING_SEPARATORS = str.maketrans("", "", "- \t")
BITS_PER_CHARACTER = 5
ISSUED_BYTES = 4
MAC_BYTES = 6
CODE_CHARACTERS = (ISSUED_BYTES + MAC_BYTES) * 8 // BITS_PER_CHARACTER
GROUP_LENGTH = 4
CODE_MESSAGE_PREFIX = b"helm-unlock-code/v1|"
CODE_LIFETIME_SECONDS = 300
CLOCK_SKEW_SECONDS = 5


class CodeReading(FrozenModel):
    verdict: CodeVerdict
    raw: bytes = b""
    issued: int = 0


def to_crockford(raw: bytes) -> str:
    number = int.from_bytes(raw, "big")
    characters = len(raw) * 8 // BITS_PER_CHARACTER
    return "".join(CROCKFORD_ALPHABET[(number >> (BITS_PER_CHARACTER * (characters - 1 - position))) & 0b11111] for position in range(characters))


def from_crockford(text: str) -> bytes | None:
    if len(text) != CODE_CHARACTERS or any(character not in CROCKFORD_ALPHABET for character in text):
        return None
    number = 0
    for character in text:
        number = (number << BITS_PER_CHARACTER) | CROCKFORD_ALPHABET.index(character)
    return number.to_bytes(ISSUED_BYTES + MAC_BYTES, "big")


def grouped(text: str) -> str:
    return "-".join(text[start : start + GROUP_LENGTH] for start in range(0, len(text), GROUP_LENGTH))


class UnlockCodes:
    """Mints a code in harness web unlock and reads a typed one in the server; both hold only the unlock purpose key."""

    def __init__(self, owner_key: OwnerKey) -> None:
        self.__unlock_key = owner_key.derive(UNLOCK_LABEL)

    def mac_of(self, issued_bytes: bytes) -> bytes:
        return keyed_digest(self.__unlock_key, CODE_MESSAGE_PREFIX + issued_bytes)[:MAC_BYTES]

    def mint(self, now: float) -> str:
        issued_bytes = int(now).to_bytes(ISSUED_BYTES, "big")
        return grouped(to_crockford(issued_bytes + self.mac_of(issued_bytes)))

    def read(self, typed: str, now: float) -> CodeReading:
        raw = from_crockford(typed.upper().translate(TYPING_SEPARATORS).translate(CROCKFORD_ALIASES))
        if raw is None:
            return CodeReading(verdict="malformed")
        issued_bytes, mac = raw[:ISSUED_BYTES], raw[ISSUED_BYTES:]
        if not hmac.compare_digest(self.mac_of(issued_bytes), mac):
            return CodeReading(verdict="forged")
        issued = int.from_bytes(issued_bytes, "big")
        if issued > now + CLOCK_SKEW_SECONDS or int(now) - issued > CODE_LIFETIME_SECONDS:
            return CodeReading(verdict="expired", raw=raw, issued=issued)
        return CodeReading(verdict="valid", raw=raw, issued=issued)
