"""Cost per successful onboarding call: GSTIN -> PAN (from GSTIN) -> IFSC.

Turn counts and outcomes come from the simulation in bench_repair.py; prices
and durations are assumptions stated below. Change them and re-run.
"""

from __future__ import annotations

import random
from collections import Counter

from bench_repair import simulate, simulate_pan_via_gstin
from idcapture.generate import random_ifsc

# --- Prices (Sarvam public pricing pages, Dec 2026; check the dashboard) ----
STT_PER_HOUR = 30.0            # Rs, streaming speech-to-text, billed per second
TTS_PER_10K_CHARS = 30.0       # Rs, Bulbul v3
LLM_IN_PER_M = 10.0            # Rs per 1M input tokens (Sarvam-105B, introductory)
LLM_OUT_PER_M = 25.0           # Rs per 1M output tokens
TELEPHONY_PER_MIN = 0.40       # Rs, Sarvam telephony add-on

# --- Call shape (assumptions) ------------------------------------------------
AGENT_TURN_SEC, AGENT_TURN_CHARS = 9, 120   # one agent question or read-back
CALLER_TURN_SEC = 6                         # one caller reply or dictation
GAP_SEC = 1                                 # response time between turns
INTRO_SEC, INTRO_CHARS = 20, 250            # greeting, AI disclosure, consent
OUTRO_SEC, OUTRO_CHARS = 10, 100
LLM_SHARE_OF_TURNS = 0.25                   # LLM only for unexpected replies
LLM_IN_TOKENS, LLM_OUT_TOKENS = 1500, 60

# --- Outside the voice agent (assumptions) ----------------------------------
HUMAN_FALLBACK_COST = 40.0     # Rs: ~6 min of an agent at ~Rs 400/hour loaded


def call_cost(turns: int) -> tuple[float, float]:
    """(rupees, minutes) for a call with this many agent turns."""
    seconds = INTRO_SEC + OUTRO_SEC + turns * (AGENT_TURN_SEC + CALLER_TURN_SEC + 2 * GAP_SEC)
    minutes = seconds / 60
    chars = INTRO_CHARS + OUTRO_CHARS + turns * AGENT_TURN_CHARS
    llm_calls = turns * LLM_SHARE_OF_TURNS
    stt = STT_PER_HOUR * seconds / 3600          # the whole call is streamed
    tts = TTS_PER_10K_CHARS * chars / 10_000
    llm = llm_calls * (LLM_IN_TOKENS * LLM_IN_PER_M + LLM_OUT_TOKENS * LLM_OUT_PER_M) / 1e6
    tel = TELEPHONY_PER_MIN * minutes
    return stt + tts + llm + tel, minutes


def main(n: int = 3000, seed: int = 7) -> None:
    rng = random.Random(seed)
    outcomes = Counter()
    total_cost = total_min = 0.0
    parts = Counter()
    for _ in range(n):
        o1, t1, _ = simulate_pan_via_gstin(rng)   # GSTIN + PAN
        o2, t2, _ = simulate(rng, "IFSC", random_ifsc(rng))
        turns = t1 + t2
        cost, minutes = call_cost(turns)
        total_cost += cost
        total_min += minutes
        if "fallback" in (o1, o2) or "too_many_turns" in (o1, o2):
            outcomes["handed to human"] += 1
            total_cost += HUMAN_FALLBACK_COST
        elif "saved_wrong" in (o1, o2):
            outcomes["saved with a wrong ID"] += 1
        else:
            outcomes["fully correct"] += 1
        parts["turns"] += turns

    ok = outcomes["fully correct"]
    print(f"{n} simulated onboarding calls (GSTIN, PAN from GSTIN, IFSC)\n")
    for k in ("fully correct", "saved with a wrong ID", "handed to human"):
        print(f"  {k:24} {100 * outcomes[k] / n:5.1f}%")
    print(f"\n  avg agent turns          {parts['turns'] / n:5.1f}")
    print(f"  avg call length          {total_min / n:5.2f} min")
    one, _ = call_cost(round(parts['turns'] / n))
    print(f"  voice cost, average call Rs {one:5.2f}")
    print(f"  cost per fully correct onboarding (incl. human fallbacks) Rs {total_cost / ok:5.2f}")
    print(f"  all-human baseline per onboarding Rs {HUMAN_FALLBACK_COST:5.2f} (assumed)")

    # Where the money goes, for an average call
    t = round(parts["turns"] / n)
    seconds = INTRO_SEC + OUTRO_SEC + t * (AGENT_TURN_SEC + CALLER_TURN_SEC + 2 * GAP_SEC)
    chars = INTRO_CHARS + OUTRO_CHARS + t * AGENT_TURN_CHARS
    print("\n  cost split, average call:")
    print(f"    speech-to-text  Rs {STT_PER_HOUR * seconds / 3600:5.2f}")
    print(f"    text-to-speech  Rs {TTS_PER_10K_CHARS * chars / 10_000:5.2f}")
    print(f"    LLM             Rs {t * LLM_SHARE_OF_TURNS * (LLM_IN_TOKENS * LLM_IN_PER_M + LLM_OUT_TOKENS * LLM_OUT_PER_M) / 1e6:5.2f}")
    print(f"    telephony       Rs {TELEPHONY_PER_MIN * seconds / 60:5.2f}")


if __name__ == "__main__":
    main()
