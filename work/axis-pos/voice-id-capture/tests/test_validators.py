import random

import pytest

from idcapture.generate import make_gstin, random_gstin, random_ifsc, random_pan
from idcapture.validators import cross_check, gstin_check_char, is_valid, validate


def test_official_gstin_sample_checksum():
    # Sample GSTIN used in GST documentation.
    assert gstin_check_char("27AAPFU0939F1Z") == "V"
    assert is_valid("GSTIN", "27AAPFU0939F1ZV")


@pytest.mark.parametrize("kind,value", [
    ("PAN", "AAPFU0939F"),
    ("PAN", "abcpd1234e"),          # lowercase is cleaned
    ("PAN", "ABCPD 1234 E"),        # spaces are cleaned
    ("IFSC", "UTIB0000123"),
    ("IFSC", "SBIN0001234"),
])
def test_valid_ids(kind, value):
    assert is_valid(kind, value)


@pytest.mark.parametrize("kind,value,code", [
    ("PAN", "AAPFU0939", "length"),
    ("PAN", "AAPDU0939F", "slot"),        # D is not a PAN holder type
    ("PAN", "AAPFU09O9F", "slot"),        # letter O where a digit must be
    ("GSTIN", "27AAPFU0939F1ZX", "checksum"),
    ("GSTIN", "45AAPFU0939F1ZJ", "state"),
    ("IFSC", "UTIBO000123", "slot"),      # 5th character must be zero
])
def test_invalid_ids(kind, value, code):
    result = validate(kind, value)
    assert not result.valid
    assert code in {i.code for i in result.issues}


def test_unknown_bank_is_a_warning_not_an_error():
    result = validate("IFSC", "ZZZZ0000123")
    assert result.valid
    assert result.issues[0].code == "bank_unknown"


def test_checksum_catches_every_single_character_change():
    rng = random.Random(1)
    for _ in range(200):
        g = random_gstin(rng)
        pos = rng.randrange(15)
        for ch in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if ch == g[pos]:
                continue
            assert not is_valid("GSTIN", g[:pos] + ch + g[pos + 1:])


def test_generators_produce_valid_ids():
    rng = random.Random(7)
    for _ in range(300):
        assert is_valid("PAN", random_pan(rng))
        assert is_valid("GSTIN", random_gstin(rng))
        assert is_valid("IFSC", random_ifsc(rng))


def test_cross_checks():
    pan = "AAPFU0939F"
    assert cross_check(pan=pan, gstin=make_gstin("27", pan)) == []
    assert cross_check(pan="AAPFU0939G", gstin="27AAPFU0939F1ZV")
    assert cross_check(gstin="27AAPFU0939F1ZV", state="Karnataka")
    assert cross_check(gstin="27AAPFU0939F1ZV", state="Maharashtra") == []
    assert cross_check(pan="ABCPS1234D", surname="Sharma") == []
    assert cross_check(pan="ABCPJ1234D", surname="Sharma")
