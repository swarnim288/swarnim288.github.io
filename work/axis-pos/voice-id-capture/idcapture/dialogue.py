"""Decide what the agent says next while capturing one ID field.

Product rules encoded here (see DECISIONS.md for the reasoning):

1. Never save a repaired ID without the caller confirming it. A wrong PAN
   costs far more than one extra turn.
2. Ask the smallest question that resolves the doubt: one character
   ("B as in Bombay, or T as in Thane?") before one chunk, before the
   whole number.
3. Use what we already know before asking: a GSTIN contains the PAN.
4. After three failed rounds, stop and fall back (keypad or a human),
   instead of frustrating the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .repair import Candidate, candidates
from .spoken import normalize
from .validators import IFSC_BANK_CODES, SPECS, clean, validate

CUE_WORDS = {
    "A": "Agra", "B": "Bombay", "C": "Chennai", "D": "Delhi", "E": "Elephant",
    "F": "Faridabad", "G": "Goa", "H": "Hyderabad", "I": "India", "J": "Jaipur",
    "K": "Kolkata", "L": "Lucknow", "M": "Mumbai", "N": "Nagpur", "O": "Odisha",
    "P": "Pune", "Q": "Queen", "R": "Ranchi", "S": "Surat", "T": "Thane",
    "U": "Udaipur", "V": "Varanasi", "W": "Warangal", "X": "X-ray",
    "Y": "Yellow", "Z": "Zebra",
}

YES = {"yes", "yeah", "yep", "haan", "han", "ha", "ji", "sahi", "correct",
       "right", "theek", "thik", "bilkul", "ok", "okay", "hmm", "haanji"}
NO = {"no", "nahi", "nahin", "galat", "wrong", "incorrect", "na", "nope"}

MAX_ROUNDS = 3
CLOSE_RATIO = 2.0  # top candidate must beat the next by this factor to be "clear"


def say_char(ch: str, cue: bool = False) -> str:
    if ch.isdigit():
        return ch
    return f"{ch} as in {CUE_WORDS[ch]}" if cue else ch


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def readback(kind: str, value: str) -> str:
    """'A A B C U, 9 6 0 3, R': chunked the way people say the ID."""
    spec = SPECS[kind]
    parts = [" ".join(value[s - 1:e]) for s, e, _ in spec.chunks]
    return ", ".join(parts)


@dataclass
class Turn:
    action: str        # confirm | confirm_fix | ask_choice | reask_chunk | done | fallback
    say: str
    value: str | None = None
    notes: list[str] = field(default_factory=list)


class FieldCapture:
    """State for capturing one ID across several turns."""

    def __init__(self, kind: str, known_pan: str | None = None):
        self.kind = kind
        self.spec = SPECS[kind]
        self.known_pan = clean(known_pan) if known_pan else None
        self.heard = ""
        self.cands: list[Candidate] = []
        self.rounds = 0
        self.last: Turn | None = None
        self.pending_position: int | None = None
        self.pending_chunk: tuple[int, int, str] | None = None

    # ---- entry points ---------------------------------------------------

    def prefill(self, value: str, source: str) -> Turn:
        """Start from a value we already have (e.g. PAN inside a confirmed
        GSTIN) and only ask the caller to confirm it."""
        value = clean(value)
        self.heard = value
        self.cands = [Candidate(value, 1.0, [])]
        self.rounds += 1
        say = (f"From your {source}, your {self.kind} should be "
               f"{readback(self.kind, value)}. Is that right?")
        return self._set(Turn("confirm", say, value))

    def hear(self, transcript: str) -> Turn:
        """Caller dictated the ID (or part of it after a re-ask)."""
        spoken = normalize(transcript)
        text = spoken.text
        if self.pending_chunk and self.heard and len(self.heard) == self.spec.length:
            s, e, label = self.pending_chunk
            if len(text) == e - s + 1:  # caller repeated just the chunk we asked for
                text = self.heard[:s - 1] + text + self.heard[e:]
            elif len(text) != self.spec.length:
                # Neither the chunk nor the whole ID: keep what we had, ask again.
                self.rounds += 1
                if self.rounds > MAX_ROUNDS:
                    return self._fallback()
                return self._set(Turn(
                    "reask_chunk",
                    f"Sorry, I need all {e - s + 1} characters of the {label}. "
                    f"Could you say them again?", notes=spoken.notes))
        self.pending_chunk = None
        self.heard = text
        self.rounds += 1
        turn = self._decide()
        turn.notes = spoken.notes + turn.notes
        return turn

    def answer(self, transcript: str) -> Turn:
        """Caller replied to our last question."""
        last = self.last
        if last is None or last.action in ("reask_chunk",):
            return self.hear(transcript)
        words = set(transcript.lower().replace(",", " ").split())

        if last.action in ("confirm", "confirm_fix"):
            if words & YES and not words & NO:
                return self._finish(last.value)
            # "no" -> drop that reading and try the next best, or re-ask
            self.cands = [c for c in self.cands if c.value != last.value]
            said = normalize(transcript).text
            if len(said) == self.spec.length:  # they said the whole thing again
                return self.hear(transcript)
            self.rounds += 1
            return self._from_candidates(self.cands, reask_reason="caller rejected")

        if last.action == "ask_choice":
            ch = normalize(transcript).text[-1:]  # "B", "B for Bombay", "haan B"
            if not ch:  # just the cue word: "Bombay wala"
                cue_letters = {v.lower(): k for k, v in CUE_WORDS.items()}
                ch = next((cue_letters[w] for w in words if w in cue_letters), "")
            p = self.pending_position
            if ch and p:
                remaining = [c for c in self.cands if c.value[p - 1] == ch]
                self.rounds += 1
                if remaining:
                    return self._from_candidates(remaining, after_choice=True)
                fixed = self.heard[:p - 1] + ch + self.heard[p:]
                if validate(self.kind, fixed).valid:
                    return self._confirm(fixed, f"{ordinal(p)} character set to {ch}")
            return self._reask_chunk(self._chunk_for(p or 1))

        return self.hear(transcript)

    # ---- decisions -------------------------------------------------------

    def _decide(self) -> Turn:
        if self.rounds > MAX_ROUNDS:
            return self._fallback()
        cands = candidates(self.kind, self.heard)
        if self.kind == "GSTIN" and self.known_pan:
            cands = self._use_known_pan(cands)
        return self._from_candidates(cands)

    def _use_known_pan(self, cands: list[Candidate]) -> list[Candidate]:
        """A GSTIN contains the PAN (characters 3-12). If we already have the
        PAN, prefer readings that agree with it, and try splicing it in."""
        pan = self.known_pan
        out = []
        for c in cands:
            c.score *= 3.0 if c.value[2:12] == pan else 0.1
            out.append(c)
        if len(self.heard) == 15:
            spliced = self.heard[:2] + pan + self.heard[12:]
            if spliced != self.heard and validate("GSTIN", spliced).valid:
                if all(c.value != spliced for c in out):
                    out.append(Candidate(spliced, 2.0, []))
        return sorted(out, key=lambda c: -c.score)

    def _from_candidates(self, cands: list[Candidate], reask_reason: str = "",
                         after_choice: bool = False) -> Turn:
        self.cands = cands
        if self.rounds > MAX_ROUNDS:
            return self._fallback()
        if not cands:
            return self._reask_chunk(self._chunk_for_heard())

        top = cands[0]
        if not top.changes and top.score >= 1.0 and top.value == clean(self.heard):
            return self._confirm(top.value)

        close = [c for c in cands[1:] if c.score * CLOSE_RATIO > top.score]
        if not close:
            # The caller just chose this character themselves: a plain read-back
            # is enough; explaining the fix again would sound robotic.
            return self._confirm(top.value) if after_choice else self._confirm_fix(top)
        if len(close) <= 2 and any(ch.proposed for ch in top.changes):
            # One yes/no-style question about a single character splits the
            # candidates; cheaper for the caller than repeating a chunk.
            return self._ask_choice(top, close[0])
        return self._reask_chunk(self._chunk_for_disputed([top] + close))

    # ---- turns -------------------------------------------------------------

    def _confirm(self, value: str, note: str = "") -> Turn:
        t = Turn("confirm",
                 f"Let me read that back: {readback(self.kind, value)}. Is that right?",
                 value, [note] if note else [])
        return self._set(t)

    def _confirm_fix(self, cand: Candidate) -> Turn:
        fixes = []
        if self.kind == "IFSC" and any(c.position <= 4 for c in cand.changes):
            bank = IFSC_BANK_CODES.get(cand.value[:4], "")
            heard_code = clean(self.heard)[:4]
            say = (f"{' '.join(heard_code)} isn't a bank code I know. Did you mean "
                   f"{' '.join(cand.value[:4])}, {bank}? That makes it "
                   f"{readback(self.kind, cand.value)}. Is that correct?")
            return self._set(Turn("confirm_fix", say, cand.value))
        for ch in cand.changes:
            if ch.proposed == "":
                fixes.append(f"I think I heard an extra {say_char(ch.heard)}")
            else:
                fixes.append(f"I heard {say_char(ch.heard)} as the {ordinal(ch.position)} "
                             f"character, but the number only works with "
                             f"{say_char(ch.proposed, cue=True)}")
        if not cand.changes:  # came from the known PAN
            fixes.append("I matched it with the PAN you gave earlier")
        say = ("; ".join(fixes) + f". So it would be {readback(self.kind, cand.value)}. "
               "Is that correct?")
        return self._set(Turn("confirm_fix", say, cand.value))

    def _ask_choice(self, a: Candidate, b: Candidate) -> Turn:
        diff = [i for i in range(self.spec.length) if a.value[i] != b.value[i]]
        # prefer asking about a position the top candidate changed
        changed = {c.position - 1 for c in a.changes if c.proposed}
        pos = next((i for i in diff if i in changed), diff[0])
        self.pending_position = pos + 1
        other = b.value[pos] if b.value[pos] != a.value[pos] else self.heard[pos]
        say = (f"Just to check the {ordinal(pos + 1)} character: was it "
               f"{say_char(a.value[pos], cue=True)}, or {say_char(other, cue=True)}?")
        return self._set(Turn("ask_choice", say))

    def _reask_chunk(self, chunk: tuple[int, int, str] | None) -> Turn:
        if chunk is None or len(self.heard) != self.spec.length:
            self.pending_chunk = None
            first = self.spec.chunks[0][2]
            say = (f"Sorry, I didn't catch the full {self.kind}. Could you say it slowly, "
                   f"starting with the {first}?")
        else:
            self.pending_chunk = chunk
            say = f"Could you repeat just the {chunk[2]} of the {self.kind}?"
        return self._set(Turn("reask_chunk", say))

    def _fallback(self) -> Turn:
        say = (f"This line is making the {self.kind} hard to hear. I'll send you a link "
               f"to type it in, or I can connect you to a colleague. Which would you prefer?")
        return self._set(Turn("fallback", say))

    def _finish(self, value: str | None) -> Turn:
        return self._set(Turn("done", f"Thank you, {self.kind} saved.", value))

    def _set(self, t: Turn) -> Turn:
        self.last = t
        return t

    # ---- choosing what to re-ask ------------------------------------------

    def _chunk_for(self, position: int) -> tuple[int, int, str]:
        for s, e, label in self.spec.chunks:
            if s <= position <= e:
                return (s, e, label)
        return self.spec.chunks[0]

    def _chunk_for_heard(self) -> tuple[int, int, str] | None:
        if len(self.heard) != self.spec.length:
            return None
        bad = validate(self.kind, self.heard).bad_positions
        return self._chunk_for(bad[0]) if bad else None

    def _chunk_for_disputed(self, cands: list[Candidate]) -> tuple[int, int, str] | None:
        if len(self.heard) != self.spec.length:
            return None
        votes: dict[tuple[int, int, str], int] = {}
        for c in cands:
            for ch in c.changes:
                chunk = self._chunk_for(ch.position)
                votes[chunk] = votes.get(chunk, 0) + 1
        return max(votes, key=votes.get) if votes else None
