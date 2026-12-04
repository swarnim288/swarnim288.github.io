import pytest

from idcapture.spoken import normalize


@pytest.mark.parametrize("transcript,expected", [
    ("A A B C U nine six zero three R", "AABCU9603R"),
    ("double A B C U nau chhe zero teen R", "AABCU9603R"),
    ("A A B for Bombay C U ninety six zero three R", "AABCU9603R"),
    ("AABCU 9603R", "AABCU9603R"),
    ("two seven A A P F U zero nine three nine F one Z V", "27AAPFU0939F1ZV"),
    ("twenty seven", "27"),
    ("triple nine", "999"),
    ("नौ छह ० ३", "9603"),
    ("nine four three", "943"),          # "four" after a digit is a digit
    ("D as in Delhi P se Pune", "DP"),
    ("umm mera PAN hai A B C", "ABC"),   # fillers dropped
    ("hello A B", "AB"),                 # lowercase words are not letters
    ("U T I B zero zero zero", "UTIB000"),
])
def test_normalize(transcript, expected):
    assert normalize(transcript).text == expected


def test_cue_word_overrides_misheard_letter():
    r = normalize("A A D for Bombay")
    assert r.text == "AAB"
    assert any("changed 'D' to 'B'" in n for n in r.notes)


def test_restart_correction():
    r = normalize("A A B C, no sorry, A A P C U 9 6 0 3 R")
    assert r.text == "AAPCU9603R"
    assert any("restarted" in n for n in r.notes)


def test_single_character_correction():
    assert normalize("A A B, nahi, P C U").text == "AAPCU"


def test_double_you_is_flagged_as_ambiguous():
    r = normalize("double you")
    assert r.text == "W"
    assert any("UU" in n for n in r.notes)
