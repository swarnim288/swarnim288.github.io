"""Turn a speech-to-text transcript of someone dictating an ID into characters.

Speech-to-text gives back words, not IDs. A caller saying their PAN can come
back as any of:

    "A A B C U nine six zero three R"
    "double A B C U nau chhe zero teen R"
    "A A B for Bombay C U ninety six zero three R"
    "AABCU 9603R"
    "umm mera PAN hai A A B... no sorry, A A P C U ..."

This module handles English and Hindi number words, letter names, "double" and
"triple", cue words ("B for Bombay", "P se Pune"), Devanagari digits and words,
filler words, and simple self-corrections ("B, no, D").

It does not decide whether the result is a valid ID; validators.py does that.
It reports anything it had to guess in `notes` so the agent can confirm it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

DIGIT_WORDS = {
    # English
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    # Hindi, romanised (several common spellings each)
    "shunya": "0", "sunya": "0", "shoonya": "0", "sifar": "0",
    "ek": "1", "do": "2", "teen": "3", "tin": "3",
    "char": "4", "chaar": "4", "paanch": "5", "panch": "5", "paach": "5",
    "chhe": "6", "chhah": "6", "che": "6", "chah": "6", "chheh": "6",
    "saat": "7", "sat": "7", "aath": "8", "ath": "8", "nau": "9", "nao": "9",
    # Hindi, Devanagari
    "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
    "पांच": "5", "पाँच": "5", "छह": "6", "छः": "6", "छै": "6",
    "सात": "7", "आठ": "8", "नौ": "9",
}

TEENS = {
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19",
}
TENS = {
    "twenty": "2", "thirty": "3", "forty": "4", "fifty": "5", "sixty": "6",
    "seventy": "7", "eighty": "8", "ninety": "9",
}

LETTER_WORDS = {
    "a": "A", "ay": "A", "ey": "A",
    "b": "B", "bee": "B", "be": "B",
    "c": "C", "see": "C", "sea": "C", "cee": "C",
    "d": "D", "dee": "D",
    "e": "E", "ee": "E",
    "f": "F", "ef": "F", "eff": "F",
    "g": "G", "gee": "G", "jee": "G",
    "h": "H", "aitch": "H", "haitch": "H", "edge": "H",
    "i": "I", "eye": "I",
    "j": "J", "jay": "J", "je": "J",
    "k": "K", "kay": "K", "ke": "K",
    "l": "L", "el": "L", "ell": "L",
    "m": "M", "em": "M",
    "n": "N", "en": "N",
    "o": "O", "oh": "O",  # "oh" is often zero; the ID slot decides later
    "p": "P", "pee": "P", "pe": "P",
    "q": "Q", "cue": "Q", "queue": "Q", "kyu": "Q",
    "r": "R", "are": "R", "aar": "R", "ar": "R",
    "s": "S", "es": "S", "ess": "S",
    "t": "T", "tee": "T", "te": "T",
    "u": "U", "you": "U", "yu": "U",
    "v": "V", "vee": "V", "ve": "V",
    "w": "W",
    "x": "X", "ex": "X", "eks": "X",
    "y": "Y", "why": "Y", "wai": "Y",
    "z": "Z", "zed": "Z", "zee": "Z", "jed": "Z",
}

REPEATS = {"double": 2, "triple": 3}
CUE_MARKERS = {"for", "four", "se", "as"}  # "B for Bombay", "P se Pune", "D as in Delhi"
CORRECTION_MARKERS = {"no", "nahi", "nahin", "sorry", "galat"}
FILLERS = {
    "um", "umm", "uh", "uhh", "hmm", "haan", "han", "ha", "achha", "acha",
    "ok", "okay", "so", "and", "then", "phir", "my", "mera", "meri", "is",
    "hai", "the", "pan", "gst", "gstin", "ifsc", "code", "number", "card",
    "capital", "small", "letter", "aur", "toh", "matlab", "it's", "its",
}

_SPLIT = re.compile(r"[\s,.;:!?\-–—/()\"']+")


@dataclass
class SpokenId:
    text: str                                       # characters, e.g. "AABCU9603R"
    notes: list[str] = field(default_factory=list)  # what was interpreted, for confirmation


def _tokens(transcript: str) -> list[str]:
    # Case is kept: speech-to-text writes spelled-out sequences in capitals
    # ("AABCU"), which is how we tell them apart from ordinary words.
    return [t for t in _SPLIT.split(transcript.strip()) if t]


def _single(raw: str) -> str | None:
    """Characters for one token, or None if it isn't part of an ID."""
    tok = raw.lower()
    if tok in DIGIT_WORDS:
        return DIGIT_WORDS[tok]
    if tok in TEENS:
        return TEENS[tok]
    if tok in LETTER_WORDS:
        return LETTER_WORDS[tok]
    # Devanagari digits ०-९
    if all("०" <= ch <= "९" for ch in tok):
        return "".join(str(ord(ch) - ord("०")) for ch in tok)
    # Already-written chunk such as "AABCU" or "9603r". Accept it if it has a
    # digit, is written in capitals, or is at most two characters; a lowercase
    # word like "hello" should not turn into five letters.
    if raw.isascii() and raw.isalnum() and (
            any(c.isdigit() for c in raw) or raw.isupper() or len(raw) <= 2):
        return raw.upper()
    return None


def _merge_corrections(segments: list[list[str]], notes: list[str]) -> list[str]:
    """Combine segments separated by "no" / "sorry" / "nahi".

    Two kinds of self-correction are common:
      restart:  "A A B C... no sorry, A A P C U 9 6 0 3 R"  -> keep the new attempt
      one char: "A A B, no, P C U ..."                       -> replace the last char
    A new segment that starts with the same two characters as the ID so far is
    treated as a restart; otherwise its first character replaces the last one.
    """
    result = list(segments[0])
    for seg in segments[1:]:
        if not seg:
            continue
        if len(seg) >= 2 and len(result) >= 2 and seg[:2] == result[:2]:
            notes.append(f"self-correction: caller restarted; dropped '{''.join(result)}'")
            result = list(seg)
        elif result:
            notes.append(f"self-correction: replaced '{result[-1]}' with '{seg[0]}'")
            result = result[:-1] + seg
        else:
            result = list(seg)
    return result


def normalize(transcript: str) -> SpokenId:
    toks = _tokens(transcript)
    segments: list[list[str]] = [[]]
    notes: list[str] = []
    i = 0

    def emit(chars: str) -> None:
        segments[-1].extend(chars)

    def last_chars() -> list[str]:
        # cue words apply to the latest character, even across a correction
        for seg in reversed(segments):
            if seg:
                return seg
        return []

    while i < len(toks):
        raw = toks[i]
        tok = raw.lower()
        nxt_raw = toks[i + 1] if i + 1 < len(toks) else None
        nxt = nxt_raw.lower() if nxt_raw else None

        # "double you" is ambiguous: the letter W, or "UU".
        if tok == "double" and nxt in ("you", "u"):
            emit("W")
            notes.append("'double you' read as W; could also be UU")
            i += 2
            continue

        # "double nine", "triple A"
        if tok in REPEATS and nxt_raw is not None:
            ch = _single(nxt_raw)
            if ch and len(ch) == 1:
                emit(ch * REPEATS[tok])
                i += 2
                continue

        # Cue words after a letter: "B for Bombay", "P se Pune", "D as in Delhi".
        prev = last_chars()
        if tok in CUE_MARKERS and prev and prev[-1].isalpha():
            j = i + 1
            if tok == "as" and j < len(toks) and toks[j].lower() == "in":
                j += 1
            if j < len(toks):
                cue = toks[j]
                if cue.isalpha() and len(cue) >= 3 and _single(cue) is None:
                    letter = cue[0].upper()
                    if letter != prev[-1]:
                        notes.append(f"cue word '{cue}' changed '{prev[-1]}' to '{letter}'")
                        prev[-1] = letter
                    else:
                        notes.append(f"cue word '{cue}' confirmed '{letter}'")
                    i = j + 1
                    continue

        # "ninety six" -> 96, "twenty" -> 20
        if tok in TENS:
            unit = DIGIT_WORDS.get(nxt or "")
            if unit and unit != "0" and nxt in ("one", "two", "three", "four", "five",
                                                "six", "seven", "eight", "nine"):
                emit(TENS[tok] + unit)
                i += 2
            else:
                emit(TENS[tok] + "0")
                i += 1
            continue

        if tok in CORRECTION_MARKERS:
            if segments[-1]:
                segments.append([])
            i += 1
            continue

        if tok in FILLERS:
            i += 1
            continue

        ch = _single(raw)
        if ch:
            emit(ch)
        else:
            notes.append(f"ignored '{raw}'")
        i += 1

    return SpokenId("".join(_merge_corrections(segments, notes)), notes)
