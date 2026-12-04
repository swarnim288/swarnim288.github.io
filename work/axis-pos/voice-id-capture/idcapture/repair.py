"""Repair a misheard ID using the ID's own rules.

Sarvam's realtime speech-to-text gives one transcript, without per-word
confidence or alternative transcripts. So we create the alternatives
ourselves: swap characters that sound alike over a phone line, and keep only
the versions that pass the ID's rules (slot types, PAN holder letter, GSTIN
state code and checksum, known bank codes).

The confusion table below is a starting hypothesis built from known
speech-recognition confusions (the "E-set" B/C/D/E/G/P/T/V/Z, M/N, and so on)
plus Hindi/Hinglish pairs. The testing phase replaces these weights with ones
measured from real recordings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations, product

from .validators import IFSC_BANK_CODES, SPECS, clean, validate

# (characters that get confused with each other, weight, why)
_GROUPS = [
    ("BCDEGPTVZ", 0.35, "E-set: letter names ending in an 'ee' sound"),
    ("AHJK", 0.35, "A-set: 'ay', 'aitch', 'jay', 'kay' rhyme"),
    ("FLMNSX", 0.35, "letter names starting with an 'e' sound: ef, el, em, en, es, ex"),
    ("IY", 0.4, "eye / why"),
    ("QUW", 0.35, "cue / you / double-you"),
]

# (a, b, weight, why): specific pairs, stronger than the group default
_PAIRS = [
    ("B", "D", 0.8, "bee / dee: the classic phone-line confusion"),
    ("B", "P", 0.7, "bee / pee"),
    ("B", "V", 0.7, "bee / vee; also b/v merge in many Indian accents"),
    ("D", "T", 0.6, "dee / tee"),
    ("P", "T", 0.5, "pee / tee"),
    ("M", "N", 0.8, "em / en"),
    ("F", "S", 0.6, "ef / es"),
    ("S", "X", 0.5, "es / ex"),
    ("G", "J", 0.7, "Indian English often says G as 'jee'"),
    ("J", "Z", 0.5, "Z said as 'zed' or 'jed'"),
    ("0", "O", 0.9, "zero said as 'oh'"),
    ("1", "I", 0.3, "one / I written as 1"),
    ("8", "A", 0.6, "eight / ay"),
    ("8", "H", 0.5, "Hindi aath / aitch"),
    ("2", "U", 0.4, "two / you"),
    ("2", "Q", 0.3, "two / cue"),
    ("2", "D", 0.4, "Hindi do / dee"),
    ("3", "T", 0.4, "Hindi teen / tee"),
    ("7", "S", 0.3, "Hindi saat / ess"),
    ("4", "R", 0.3, "Hindi chaar / aar"),
    ("9", "N", 0.3, "Hindi nau / en"),
    ("5", "9", 0.6, "five / nine on narrowband audio"),
    ("7", "8", 0.6, "Hindi saat / aath rhyme"),
]

DELETE_WEIGHT = 0.5      # an extra character crept in ("a", a filler heard as a letter)
UNKNOWN_BANK_PRIOR = 0.25  # IFSC with a bank code not in our list
MAX_FORCED = 4           # more broken positions than this = too garbled to repair


def _build_table() -> dict[str, dict[str, float]]:
    table: dict[str, dict[str, float]] = {}

    def add(a: str, b: str, w: float) -> None:
        for x, y in ((a, b), (b, a)):
            row = table.setdefault(x, {})
            row[y] = max(w, row.get(y, 0.0))

    for chars, w, _ in _GROUPS:
        for a, b in combinations(chars, 2):
            add(a, b, w)
    for a, b, w, _ in _PAIRS:
        add(a, b, w)
    return table


CONFUSIONS = _build_table()


def neighbours(ch: str, allowed: str) -> list[tuple[str, float]]:
    """Characters that `ch` is often misheard as, limited to what the slot allows."""
    return sorted(((c, w) for c, w in CONFUSIONS.get(ch, {}).items() if c in allowed),
                  key=lambda cw: -cw[1])


@dataclass
class Change:
    position: int  # 1-based
    heard: str
    proposed: str  # "" = character removed


@dataclass
class Candidate:
    value: str
    score: float
    changes: list[Change] = field(default_factory=list)


def _prior(kind: str, value: str) -> float:
    if kind == "IFSC" and value[:4] not in IFSC_BANK_CODES:
        return UNKNOWN_BANK_PRIOR
    return 1.0


def candidates(kind: str, heard: str, max_free_edits: int = 1,
               limit: int = 5) -> list[Candidate]:
    """Valid IDs the caller probably said, best first.

    Positions where the heard character is not even allowed (a letter where a
    digit must be) are "forced" edits. On top of those we allow up to
    `max_free_edits` swaps elsewhere, and stop at the smallest number of edits
    that yields a valid ID (fewest assumptions wins).
    """
    spec = SPECS[kind]
    heard = clean(heard)

    if len(heard) == spec.length:
        bases = [(heard, 1.0, [])]
    elif len(heard) == spec.length + 1:
        bases = [(heard[:i] + heard[i + 1:], DELETE_WEIGHT, [Change(i + 1, heard[i], "")])
                 for i in range(len(heard))]
    else:
        return []  # missing characters can't be guessed; re-ask

    found: dict[str, Candidate] = {}
    for base, base_w, base_changes in bases:
        forced = [i for i, (ch, allowed) in enumerate(zip(base, spec.slots))
                  if ch not in allowed]
        if len(forced) > MAX_FORCED:
            continue
        forced_opts = [neighbours(base[i], spec.slots[i]) for i in forced]
        if any(not opts for opts in forced_opts):
            continue  # a broken position with no plausible fix
        free = [i for i in range(spec.length) if i not in forced]

        for forced_choice in product(*forced_opts):
            fixed = list(base)
            w = base_w
            changes = list(base_changes)
            for i, (c, cw) in zip(forced, forced_choice):
                changes.append(Change(i + 1, base[i], c))
                fixed[i] = c
                w *= cw

            for k in range(max_free_edits + 1):
                level_hit = False
                for positions in combinations(free, k):
                    opt_lists = [neighbours(fixed[p], spec.slots[p]) for p in positions]
                    for choice in product(*opt_lists):
                        val = list(fixed)
                        w2 = w
                        ch2 = list(changes)
                        for p, (c, cw) in zip(positions, choice):
                            ch2.append(Change(p + 1, fixed[p], c))
                            val[p] = c
                            w2 *= cw
                        s = "".join(val)
                        if not validate(kind, s).valid:
                            continue
                        prior = _prior(kind, s)
                        score = w2 * prior
                        if s not in found or found[s].score < score:
                            found[s] = Candidate(s, score, sorted(ch2, key=lambda c: c.position))
                        if prior == 1.0:
                            level_hit = True
                if level_hit:
                    break  # don't add more edits once a clean candidate exists

    ranked = sorted(found.values(), key=lambda c: -c.score)
    return ranked[:limit]
