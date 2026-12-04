"""Text-only walkthrough of the capture logic: no audio, no API keys.

Each scenario is what speech-to-text might return, followed by the caller's
replies. Run:  python3 demo.py
"""

from idcapture.dialogue import FieldCapture

SCENARIOS = [
    ("Clean PAN, read back once", "PAN", None,
     ["A A B C U nine six zero three R"], ["haan sahi hai"]),
    ("GSTIN with one misheard letter: checksum finds it", "GSTIN", None,
     ["two seven A A D F U zero nine three nine F one Z V"], ["yes"]),
    ("PAN holder letter misheard: two close options, ask one character", "PAN", None,
     ["A A B D U 9 6 0 3 R"], ["B for Bombay", "haan"]),
    ("GSTIN 5/9 confusion: ask about the digit", "GSTIN", None,
     ["27 A A P F U 0 5 3 9 F 1 Z V"], ["nine", "yes"]),
    ("GSTIN garbled, but PAN already known", "GSTIN", "AAPFU0939F",
     ["27 A A P F U 0 5 3 9 F 1 Z V"], ["yes"]),
    ("IFSC with an unknown bank code", "IFSC", None,
     ["U T I D zero zero zero zero one two three"], ["yes"]),
    ("Caller restarts mid-way (Hinglish)", "PAN", None,
     ["mera PAN hai A A B C, nahi sorry, A A P C U nau chhe zero teen R"], ["haan"]),
    ("Missing a character: re-ask from the start", "PAN", None,
     ["A A B C nine six zero three R"], ["A A B C U 9 6 0 3 R", "yes"]),
]


def run() -> None:
    for title, kind, known_pan, dictation, replies in SCENARIOS:
        print(f"\n=== {title} ===")
        cap = FieldCapture(kind, known_pan=known_pan)
        print(f"Caller: {dictation[0]}")
        turn = cap.hear(dictation[0])
        print(f"Agent [{turn.action}]: {turn.say}")
        for note in turn.notes:
            print(f"   note: {note}")
        for reply in replies:
            if turn.action in ("done", "fallback"):
                break
            print(f"Caller: {reply}")
            turn = cap.answer(reply)
            print(f"Agent [{turn.action}]: {turn.say}")
        if turn.action == "done":
            print(f"   SAVED: {turn.value}")


if __name__ == "__main__":
    run()
