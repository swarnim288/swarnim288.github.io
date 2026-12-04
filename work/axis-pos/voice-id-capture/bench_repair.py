"""Simulated mishearing benchmark for the capture logic.

What it does: generate valid made-up IDs, corrupt one character the way a
phone line might (using the confusion table), run the full dialogue with a
simulated caller, and count outcomes.

What it is NOT: an accuracy claim. Errors are drawn from the same table the
repair uses, so repair looks better here than it will on real speech. Its job
is to check the decision logic (does it ask sensible questions, does it ever
save a wrong ID, how many turns does it cost) before we have recordings.

Simulated caller:
  - answers choice questions and chunk re-asks truthfully
  - re-dictation is misheard again with probability REHEAR_ERROR
  - notices a wrong plain read-back with probability CATCH_PLAIN
  - notices a wrong value when the agent points out the change: CATCH_POINTED
    (people often say "yes" to a read-back without really listening)
"""

from __future__ import annotations

import random
from collections import Counter

from idcapture.dialogue import FieldCapture
from idcapture.generate import random_gstin, random_ifsc, random_pan
from idcapture.repair import CONFUSIONS
from idcapture.validators import SPECS

REHEAR_ERROR = 0.3
CATCH_PLAIN = 0.8
CATCH_POINTED = 0.95
MAX_TURNS = 10


def mishear(rng: random.Random, value: str) -> str:
    """Swap one character for one it is often confused with."""
    positions = [i for i, ch in enumerate(value) if ch in CONFUSIONS]
    i = rng.choice(positions)
    options = list(CONFUSIONS[value[i]].items())
    ch = rng.choices([c for c, _ in options], weights=[w for _, w in options])[0]
    return value[:i] + ch + value[i + 1:]


def maybe_mishear(rng: random.Random, value: str) -> str:
    return mishear(rng, value) if rng.random() < REHEAR_ERROR else value


def spaced(s: str) -> str:
    return " ".join(s)


def simulate(rng: random.Random, kind: str, truth: str) -> tuple[str, int, str]:
    cap = FieldCapture(kind)
    turn = cap.hear(spaced(mishear(rng, truth)))
    return _run(rng, cap, turn, truth)


def simulate_pan_via_gstin(rng: random.Random) -> tuple[str, int, str]:
    """Flow B: capture GSTIN first, then offer the PAN inside it for confirmation."""
    gstin = random_gstin(rng)
    outcome, t1, first = simulate(rng, "GSTIN", gstin)
    if outcome != "saved_correct":
        # a wrong or failed GSTIN means we fall back to asking PAN directly
        o2, t2, _ = simulate(rng, "PAN", gstin[2:12])
        return o2, t1 + t2, first
    # (a saved-but-wrong GSTIN would carry a wrong PAN; counted via the branch above)
    cap = FieldCapture("PAN")
    o2, t2, _ = _run(rng, cap, cap.prefill(gstin[2:12], "GSTIN"), gstin[2:12])
    return o2, t1 + t2, first


def _run(rng: random.Random, cap: FieldCapture, turn, truth: str) -> tuple[str, int, str]:
    first_action = turn.action
    for n in range(1, MAX_TURNS + 1):
        if turn.action == "done":
            return ("saved_correct" if turn.value == truth else "saved_wrong"), n, first_action
        if turn.action == "fallback":
            return "fallback", n, first_action
        if turn.action in ("confirm", "confirm_fix"):
            catch = CATCH_PLAIN if turn.action == "confirm" else CATCH_POINTED
            right = turn.value == truth
            says_yes = right or rng.random() > catch
            turn = cap.answer("haan" if says_yes else "nahi")
        elif turn.action == "ask_choice":
            turn = cap.answer(truth[cap.pending_position - 1])
        elif turn.action == "reask_chunk":
            if cap.pending_chunk:
                s, e, _ = cap.pending_chunk
                turn = cap.hear(spaced(maybe_mishear(rng, truth)[s - 1:e]))
            else:
                turn = cap.hear(spaced(maybe_mishear(rng, truth)))
    return "too_many_turns", MAX_TURNS, first_action


def main(n: int = 2000, seed: int = 42) -> None:
    rng = random.Random(seed)
    gens = {"PAN": random_pan, "GSTIN": random_gstin, "IFSC": random_ifsc}
    print(f"{n} simulated calls per ID type, one misheard character each\n")
    header = f"{'':6} {'saved right':>12} {'saved WRONG':>12} {'fallback':>9} {'avg turns':>10}   first response"
    print(header)
    print("-" * len(header))
    for kind, gen in gens.items():
        outcomes, turns, firsts = Counter(), [], Counter()
        for _ in range(n):
            o, t, f = simulate(rng, kind, gen(rng))
            outcomes[o] += 1
            turns.append(t)
            firsts[f] += 1
        pct = lambda k: f"{100 * outcomes[k] / n:.1f}%"
        first = ", ".join(f"{a} {100 * c / n:.0f}%" for a, c in firsts.most_common())
        print(f"{kind:6} {pct('saved_correct'):>12} {pct('saved_wrong'):>12} "
              f"{pct('fallback'):>9} {sum(turns) / n:>10.2f}   {first}")

    # Flow comparison: ask PAN directly vs. take it from the GSTIN.
    print("\nPAN capture, two flows (turns include the GSTIN in flow B)")
    for label, fn in (("A: ask PAN directly", lambda: simulate(rng, "PAN", random_pan(rng))),
                      ("B: PAN from GSTIN", lambda: simulate_pan_via_gstin(rng))):
        outcomes, turns = Counter(), []
        for _ in range(n):
            o, t, _ = fn()
            outcomes[o] += 1
            turns.append(t)
        print(f"  {label:22} saved right {100 * outcomes['saved_correct'] / n:5.1f}%   "
              f"saved WRONG {100 * outcomes['saved_wrong'] / n:5.1f}%   "
              f"avg turns {sum(turns) / n:.2f}")


if __name__ == "__main__":
    main()
