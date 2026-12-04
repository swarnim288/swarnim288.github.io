# Decisions log

The product side of the project: what we chose, why, what it costs, and how
we will know if it was right. Newest decisions at the bottom.

Status: **Decided** (built), **Hypothesis** (built, needs real-speech evidence),
**Open** (not decided yet).

---

## D1. Pipeline of separate models, not one speech-to-speech model
**Decided.** Speech-to-text → orchestrator (+ small LLM) → text-to-speech.

- **Why:** we need the transcript to validate IDs, an audit trail of what was
  heard vs. saved (KYC data), and the freedom to swap one component.
- **Trade-off:** slightly less natural turn-taking and more latency to manage
  than an end-to-end voice model.

## D2. Sarvam for speech, behind our own interfaces
**Decided.** Sarvam `saaras:v4` realtime STT and Bulbul TTS.

- **Why:** built for Indian accents, code-mixing and 8 kHz phone audio; data
  processed in India (relevant for RBI-regulated flows); the end-of-turn
  silence window and key-term hints can be changed mid-call, which enables
  per-field endpointing (D7).
- **Trade-off:** the realtime STT doesn't document per-word confidence or
  alternative transcripts. We compensate in D4.
- **Guardrail:** STT/TTS/LLM sit behind small interfaces so we can add a second
  engine (cross-check) or switch vendors.

## D3. The validator owns IDs; the LLM never writes one
**Decided.**

- **Why:** an LLM can produce a well-formed GSTIN that is wrong. A checksum,
  slot rules and the bank list cannot be talked into it.
- **LLM's job:** intent ("go back", "that was my second shop"), language
  switching, and turning messy speech into structured field updates.

## D4. Make our own alternatives with a confusion table
**Hypothesis.** When an ID fails its rules, try swapping characters that sound
alike (B/D, M/N, 5/9, Hindi saat/aath...) and keep only versions that pass.

- **Why:** replaces the missing confidence scores with something the ID's own
  structure can check.
- **Risk:** weights are educated guesses. **Test:** learn them from real
  recordings (confusion matrix per field, per region).

## D5. Never save a repaired ID without the caller confirming it
**Decided.**

- **Why:** a wrong PAN or bank account costs far more (failed KYC, payouts to the
  wrong account, manual correction) than one more turn.
- **Trade-off:** every capture costs at least one confirmation turn.

## D6. Ask the smallest question that resolves the doubt
**Decided.** Order: one character ("B as in Bombay, or T as in Thane?") →
one chunk ("just the four digits") → whole ID → fallback.

- **Why:** shorter questions mean less re-dictation, fewer new errors, and less
  frustration.
- **Rule:** if the best reading beats the next by 2× or more, propose it; if
  one or two readings are close, ask about one character; if more, re-ask the
  chunk they disagree on.

## D7. Longer end-of-turn silence while an ID is being dictated
**Hypothesis.** People pause between chunks ("27... AAPFU... 0939..."). A normal
conversational silence window cuts them off mid-ID.

- **Test:** compare silence windows (e.g. 500 ms vs 1,200 ms vs 1,800 ms) on
  dictation recordings: cut-offs vs. added delay.

## D8. Stop after three failed rounds and offer another way
**Decided.** Offer a link to type the ID, or a human.

- **Why:** a frustrated caller abandons onboarding entirely; the funnel matters
  more than voice completion.

## D9. Capture GSTIN before PAN, and take the PAN from inside the GSTIN
**Decided for merchants with a GSTIN; based on simulation.**

Simulated benchmark (`bench_repair.py`, 2,000 calls per flow, one misheard
character each, caller notices a wrong plain read-back 80% of the time):

| Flow | Saved right | Saved wrong | Avg turns |
|---|---|---|---|
| A: ask PAN directly | 77.5% | 14.3% | 3.05 |
| B: GSTIN first, PAN taken from it | 99.5% | 0.3% | 4.47 (captures both IDs) |

- **Why it works:** PAN has no checksum, so a misheard digit still looks valid
  and only the caller's attention can catch it. GSTIN has a checksum, and
  characters 3–12 of a GSTIN are the PAN.
- **Scope:** only merchants with a GSTIN; small merchants below the GST threshold
  still use flow A.
- **Caveat:** errors are simulated from the same confusion table the repair uses,
  so absolute numbers are optimistic. The gap between flows is the finding, not
  the percentages.

## D10. PAN and IFSC need an outside check
**Open.**

- **Finding:** in simulation, about 12–14% of PAN and IFSC captures end up saved
  wrong when the caller misses an error in the read-back.
- **Options:**
  - PAN verification against the name (official PAN verification APIs).
  - Validate IFSC against RBI's full IFSC list (branch must exist; we currently
    check only a partial bank list).
  - Read back with cue words for the letters most likely to be confused.
  - A penny-drop test for the bank account.
- **Decide after:** measuring the real read-back catch rate with recordings.

## D11. Optimise accuracy and fixed prompts, not the LLM price
**Decided; based on `cost_model.py`.**

Simulated 3,000 full calls (GSTIN, PAN from GSTIN, IFSC): 7.5 agent turns,
2.6 minutes, Rs 6.45 voice cost per call. Split: text-to-speech 61%,
speech-to-text 21%, telephony 17%, LLM under 1%. Including human fallbacks
(assumed Rs 40 each), cost per fully correct onboarding is Rs 12.27.

- **Lever 1:** pre-record fixed prompts (greeting, consent, questions), since
  text-to-speech is the largest cost line.
- **Lever 2:** fewer fallbacks; one fallback costs about six voice calls.
- **Not a lever:** a cheaper LLM; it would save paise.

---

## Assumptions to measure in the testing phase

| Assumption | Used where | Current value |
|---|---|---|
| Confusion weights between characters | D4, benchmark | hand-set |
| Caller notices a wrong plain read-back | benchmark | 80% |
| Caller notices a wrong value when the change is pointed out | benchmark | 95% |
| A repeated dictation is misheard again | benchmark | 30% |
| Best silence window for ID dictation | D7 | untested |
