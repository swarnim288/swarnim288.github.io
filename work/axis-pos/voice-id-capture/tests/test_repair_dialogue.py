from idcapture.dialogue import FieldCapture
from idcapture.repair import candidates


def test_valid_id_has_no_changes():
    top = candidates("PAN", "AAPFU0939F")[0]
    assert top.value == "AAPFU0939F" and top.changes == []


def test_checksum_repairs_misheard_letter():
    top = candidates("GSTIN", "27AADFU0939F1ZV")[0]
    assert top.value == "27AAPFU0939F1ZV"


def test_slot_coercion_letter_o_to_zero():
    assert candidates("PAN", "AABCU96O3R")[0].value == "AABCU9603R"


def test_unknown_bank_code_repaired_to_known_bank():
    assert candidates("IFSC", "UTID0000123")[0].value == "UTIB0000123"


def test_extra_character_is_considered():
    values = {c.value for c in candidates("PAN", "AAABCU9603R")}
    assert "AABCU9603R" in values


def test_missing_character_cannot_be_guessed():
    assert candidates("PAN", "AABC9603R") == []


def _talk(cap, first, replies):
    turn = cap.hear(first)
    turns = [turn]
    for r in replies:
        turn = cap.answer(r)
        turns.append(turn)
    return turns


def test_clean_dictation_is_read_back_then_saved():
    turns = _talk(FieldCapture("PAN"), "A A B C U nine six zero three R", ["haan"])
    assert [t.action for t in turns] == ["confirm", "done"]
    assert turns[-1].value == "AABCU9603R"


def test_repair_is_never_saved_without_confirmation():
    cap = FieldCapture("GSTIN")
    turn = cap.hear("27 A A D F U 0 9 3 9 F 1 Z V")
    assert turn.action == "confirm_fix"
    assert turn.value == "27AAPFU0939F1ZV"
    assert cap.answer("no").action != "done"


def test_close_call_asks_one_character():
    cap = FieldCapture("GSTIN")
    turn = cap.hear("27 A A P F U 0 5 3 9 F 1 Z V")
    assert turn.action == "ask_choice"
    assert "9th" in turn.say
    turn = cap.answer("nine")
    assert turn.action == "confirm" and turn.value == "27AAPFU0939F1ZV"


def test_known_pan_resolves_gstin_without_a_question():
    cap = FieldCapture("GSTIN", known_pan="AAPFU0939F")
    turn = cap.hear("27 A A P F U 0 5 3 9 F 1 Z V")
    assert turn.action == "confirm_fix" and turn.value == "27AAPFU0939F1ZV"


def test_chunk_reask_splices_answer_into_id():
    cap = FieldCapture("PAN")
    cap.heard = "AABCU9603R"
    cap.pending_chunk = (6, 9, "four digits")
    cap.last = None
    turn = cap.hear("nine five zero three")
    assert turn.value == "AABCU9503R"


def test_falls_back_after_three_failed_rounds():
    cap = FieldCapture("PAN")
    actions = [cap.hear("A B C").action for _ in range(4)]
    assert actions[-1] == "fallback"
