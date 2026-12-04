"""Deterministic validators for Indian business IDs: PAN, GSTIN and IFSC.

Design rule: the validator, never the LLM, decides whether an ID is valid.
An LLM can produce a GSTIN that looks perfect and is wrong; a checksum cannot.

Every ID is described as a list of "slots" (the characters allowed at each
position). The same slot description drives validation here and repair in
repair.py, so the two can never disagree.
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field

LETTERS = string.ascii_uppercase
DIGITS = string.digits
ALNUM = DIGITS + LETTERS

# GSTIN checksum alphabet: index of a character = its value (0-9, A=10 ... Z=35).
GSTIN_CHARSET = ALNUM

# 4th character of a PAN = type of holder.
PAN_HOLDER_TYPES = {
    "A": "Association of persons",
    "B": "Body of individuals",
    "C": "Company",
    "F": "Firm or LLP",
    "G": "Government",
    "H": "Hindu undivided family",
    "J": "Artificial juridical person",
    "L": "Local authority",
    "P": "Individual",
    "T": "Trust",
}

# First two digits of a GSTIN = state or union territory.
GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab",
    "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi",
    "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam",
    "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
    "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "25": "Daman and Diu (legacy)",
    "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "28": "Andhra Pradesh (legacy)", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman and Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other territory", "99": "Centre jurisdiction",
}

# First four letters of an IFSC = bank. A partial list of large banks; a real
# deployment would load RBI's full IFSC master list instead.
IFSC_BANK_CODES = {
    "SBIN": "State Bank of India", "HDFC": "HDFC Bank", "ICIC": "ICICI Bank",
    "UTIB": "Axis Bank", "KKBK": "Kotak Mahindra Bank",
    "PUNB": "Punjab National Bank", "BARB": "Bank of Baroda",
    "CNRB": "Canara Bank", "UBIN": "Union Bank of India",
    "BKID": "Bank of India", "IDIB": "Indian Bank",
    "IOBA": "Indian Overseas Bank", "CBIN": "Central Bank of India",
    "MAHB": "Bank of Maharashtra", "UCBA": "UCO Bank",
    "PSIB": "Punjab and Sind Bank", "YESB": "Yes Bank",
    "INDB": "IndusInd Bank", "IDFB": "IDFC First Bank", "FDRL": "Federal Bank",
    "KARB": "Karnataka Bank", "KVBL": "Karur Vysya Bank",
    "SIBL": "South Indian Bank", "TMBL": "Tamilnad Mercantile Bank",
    "CIUB": "City Union Bank", "RATN": "RBL Bank",
    "AUBL": "AU Small Finance Bank", "DBSS": "DBS Bank India",
    "BDBL": "Bandhan Bank", "ESFB": "Equitas Small Finance Bank",
    "JAKA": "Jammu and Kashmir Bank", "DCBL": "DCB Bank", "CSBK": "CSB Bank",
}


@dataclass(frozen=True)
class IdSpec:
    """Shape of an ID: allowed characters per position, and how to chunk it
    when reading it back or re-asking (1-based, inclusive positions)."""

    kind: str
    slots: tuple[str, ...]
    chunks: tuple[tuple[int, int, str], ...]

    @property
    def length(self) -> int:
        return len(self.slots)


_PAN_SLOTS = (LETTERS, LETTERS, LETTERS, "".join(PAN_HOLDER_TYPES), LETTERS,
              DIGITS, DIGITS, DIGITS, DIGITS, LETTERS)

SPECS: dict[str, IdSpec] = {
    "PAN": IdSpec(
        kind="PAN",
        slots=_PAN_SLOTS,
        chunks=((1, 5, "first five letters"), (6, 9, "four digits"),
                (10, 10, "last letter")),
    ),
    "GSTIN": IdSpec(
        kind="GSTIN",
        # state (2 digits) + PAN (10) + entity number + 'Z' + checksum.
        # 14th character is 'Z' for regular taxpayers; special registrations
        # (TDS, non-resident, UN bodies) use other formats and are out of scope.
        slots=(DIGITS, DIGITS) + _PAN_SLOTS + (DIGITS[1:] + LETTERS, "Z", ALNUM),
        chunks=((1, 2, "state code"), (3, 7, "next five letters"),
                (8, 11, "four digits"), (12, 15, "last four characters")),
    ),
    "IFSC": IdSpec(
        kind="IFSC",
        slots=(LETTERS,) * 4 + ("0",) + (ALNUM,) * 6,
        chunks=((1, 4, "bank code"), (5, 5, "fifth character"),
                (6, 11, "branch code")),
    ),
}


@dataclass
class Issue:
    code: str                    # machine-readable, e.g. "slot", "checksum"
    message: str                 # human-readable explanation
    position: int | None = None  # 1-based; None = whole ID
    hard: bool = True            # False = warning only (e.g. bank not in our list)


@dataclass
class ValidationResult:
    kind: str
    value: str
    issues: list[Issue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not any(i.hard for i in self.issues)

    @property
    def bad_positions(self) -> list[int]:
        return sorted({i.position for i in self.issues if i.hard and i.position})


def clean(value: str) -> str:
    """Uppercase and drop spaces, dashes and dots."""
    return "".join(ch for ch in value.upper() if ch.isalnum())


def gstin_check_char(first14: str) -> str:
    """Checksum character for a GSTIN (a Luhn mod-36 variant).

    Odd positions are weighted 1, even positions 2; each product is folded as
    quotient + remainder of division by 36.
    """
    total = 0
    for i, ch in enumerate(first14):
        product = GSTIN_CHARSET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return GSTIN_CHARSET[(36 - total % 36) % 36]


def _slot_issues(spec: IdSpec, value: str) -> list[Issue]:
    issues = []
    for pos, (ch, allowed) in enumerate(zip(value, spec.slots), start=1):
        if ch not in allowed:
            issues.append(Issue("slot", _slot_message(spec, pos, ch, allowed), pos))
    return issues


def _slot_message(spec: IdSpec, pos: int, ch: str, allowed: str) -> str:
    if allowed == DIGITS:
        need = "a digit"
    elif allowed == LETTERS:
        need = "a letter"
    elif len(allowed) == 1:
        need = f"'{allowed}'"
    elif spec.kind in ("PAN", "GSTIN") and allowed == "".join(PAN_HOLDER_TYPES):
        need = "a PAN holder-type letter (" + ", ".join(PAN_HOLDER_TYPES) + ")"
    else:
        need = "one of " + allowed
    return f"Position {pos} is '{ch}' but must be {need}."


def validate(kind: str, value: str) -> ValidationResult:
    spec = SPECS[kind]
    value = clean(value)
    result = ValidationResult(kind, value)

    if len(value) != spec.length:
        result.issues.append(Issue(
            "length", f"{kind} has {spec.length} characters; got {len(value)}."))
        return result

    result.issues.extend(_slot_issues(spec, value))
    if not result.valid:
        return result  # semantic checks need a well-shaped ID

    if kind == "GSTIN":
        if value[:2] not in GST_STATE_CODES:
            result.issues.append(Issue(
                "state", f"'{value[:2]}' is not a GST state code.", 1))
        expected = gstin_check_char(value[:14])
        if value[14] != expected:
            result.issues.append(Issue(
                "checksum",
                f"Checksum fails: last character should be '{expected}' if the "
                f"first 14 are right. The error can be anywhere in the number.",
                None))
    elif kind == "IFSC" and value[:4] not in IFSC_BANK_CODES:
        result.issues.append(Issue(
            "bank_unknown", f"Bank code '{value[:4]}' is not in our bank list.",
            1, hard=False))
    return result


def is_valid(kind: str, value: str) -> bool:
    return validate(kind, value).valid


# ---------------------------------------------------------------------------
# Cross-field checks: an ID that is valid on its own can still be wrong for
# this merchant. These catch it without asking the caller anything.


def cross_check(pan: str | None = None, gstin: str | None = None,
                state: str | None = None, surname: str | None = None) -> list[str]:
    """Return human-readable conflicts between fields already captured."""
    problems = []
    pan = clean(pan) if pan else None
    gstin = clean(gstin) if gstin else None

    if pan and gstin and len(gstin) == 15 and gstin[2:12] != pan:
        problems.append(f"GSTIN characters 3-12 ({gstin[2:12]}) do not match PAN {pan}.")
    if gstin and state:
        gst_state = GST_STATE_CODES.get(gstin[:2], "")
        if gst_state and state.lower() not in gst_state.lower():
            problems.append(f"GSTIN is registered in {gst_state}, but the address is in {state}.")
    if pan and surname and len(pan) == 10 and pan[3] == "P":
        if pan[4] != surname.strip()[:1].upper():
            problems.append(
                f"For an individual, PAN's 5th letter is the surname initial; "
                f"got '{pan[4]}' but surname starts with '{surname.strip()[:1].upper()}'.")
    return problems
