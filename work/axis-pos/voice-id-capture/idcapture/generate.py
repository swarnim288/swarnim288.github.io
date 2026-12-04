"""Generate made-up but correctly formatted IDs.

Used by tests now, and later to build the synthetic speech test set: every
generated ID has an exact correct answer, and none belongs to a real person.
"""

from __future__ import annotations

import random

from .validators import (DIGITS, GST_STATE_CODES, IFSC_BANK_CODES, LETTERS,
                         PAN_HOLDER_TYPES, gstin_check_char)


def random_pan(rng: random.Random, holder: str | None = None) -> str:
    holder = holder or rng.choice(list(PAN_HOLDER_TYPES))
    return ("".join(rng.choices(LETTERS, k=3)) + holder + rng.choice(LETTERS)
            + "".join(rng.choices(DIGITS, k=4)) + rng.choice(LETTERS))


def make_gstin(state_code: str, pan: str, entity: str = "1") -> str:
    first14 = f"{state_code}{pan}{entity}Z"
    return first14 + gstin_check_char(first14)


def random_gstin(rng: random.Random) -> str:
    state = rng.choice([c for c in GST_STATE_CODES if c not in ("25", "28", "97", "99")])
    pan = random_pan(rng, holder=rng.choice("CFP"))  # companies, firms, individuals
    return make_gstin(state, pan, rng.choice("123"))


def random_ifsc(rng: random.Random) -> str:
    bank = rng.choice(list(IFSC_BANK_CODES))
    return bank + "0" + "".join(rng.choices(DIGITS, k=6))
