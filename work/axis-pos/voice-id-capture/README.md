# Voice ID capture

Capturing merchant IDs (PAN, GSTIN, IFSC) correctly over a phone call, in
English and Hinglish. A follow-up to a voice onboarding prototype: this
project goes deep on the part that breaks most, spoken alphanumeric IDs.

**Status:** stage 1 of 3 (capture logic, tested in simulation). The live voice
pipeline and real-speech testing are next.

**Core idea:** speech-to-text gives one transcript with no confidence scores, so
we use the ID's own rules (format, PAN holder letter, GSTIN checksum, bank
codes) to detect a mishearing, generate likely corrections, and ask the caller
the smallest possible question.

## What's built (stage 1: the logic, no audio yet)

| Module | What it does |
|---|---|
| `idcapture/validators.py` | PAN, GSTIN (incl. checksum), IFSC rules; cross-field checks (GSTIN contains PAN, state matches address, PAN surname initial) |
| `idcapture/spoken.py` | Turns transcripts into characters: English/Hindi number words, Devanagari, letter names, "double/triple", cue words ("B for Bombay", "P se Pune"), fillers, self-corrections |
| `idcapture/repair.py` | Confusion table (E-set B/C/D/E/G/P/T/V/Z, M/N, 5/9, Hindi saat/aath...) and a search for valid IDs within one or two likely mishearings |
| `idcapture/dialogue.py` | What the agent says next: confirm, propose a fix, ask about one character, re-ask a chunk, or fall back |
| `idcapture/generate.py` | Made-up but valid IDs for tests and the future synthetic speech set |
| `demo.py` | Text-only conversations showing each path |
| `bench_repair.py` | Simulated mishearing benchmark and the PAN flow comparison |
| `cost_model.py` | Cost per call and per correct onboarding, with every price and assumption stated |
| `DECISIONS.md` | Product decisions, trade-offs and assumptions to test |

## Run

```bash
python3 demo.py          # example conversations
python3 bench_repair.py  # simulated benchmark (~1 s)
python3 -m pytest -q     # 45 tests
```

No dependencies beyond Python 3.10+ (pytest for tests).

## Early result (simulated)

| | Saved right | Saved wrong |
|---|---|---|
| GSTIN | 97.7% | 0.1% |
| PAN, asked directly | 77.5% | 14.3% |
| PAN, taken from the GSTIN | 99.5% | 0.3% |

GSTIN's checksum catches almost every mishearing; PAN has no checksum, so
asking for GSTIN first and taking the PAN from it is far safer. These numbers
come from simulated errors and are optimistic; see DECISIONS.md (D9, D10).

**Cost (`python3 cost_model.py`):** about Rs 6.45 of voice cost per 2.6-minute
call, Rs 12.27 per fully correct onboarding including human fallbacks.
Text-to-speech is 61% of voice cost; the LLM is under 1% (DECISIONS.md, D11).

## Next stages

1. **Voice pipeline:** Pipecat + Sarvam realtime STT (`saaras:v4`) and Bulbul TTS;
   per-field silence window and key-term hints; latency logging per stage.
2. **LLM layer:** intent and corrections only, via structured field updates.
3. **Testing:** synthetic speech plus real recordings; learn the confusion table
   from data; measure read-back catch rates.
