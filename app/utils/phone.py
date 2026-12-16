"""Phone numbers as +250 788 123 456: Rwandan numbers in any common form are normalised; others kept as typed."""
import re

RWANDA = "250"


def digits_of(text):
    return re.sub(r"\D", "", text or "")


def format_phone(text):
    """Tidy a phone number for saving and showing. Returns '' for empty input."""
    text = (text or "").strip()
    d = digits_of(text)
    if not d:
        return ""
    if d.startswith(RWANDA) and len(d) == 12:          # 250788123456
        local = d[3:]
    elif d.startswith("0") and len(d) == 10:           # 0788123456
        local = d[1:]
    elif len(d) == 9 and d[0] == "7":                  # 788123456
        local = d
    else:                                              # another country: keep the person's own grouping
        return re.sub(r"[\s().-]+", " ", text).strip()
    return f"+{RWANDA} {local[0:3]} {local[3:6]} {local[6:9]}"


def phone_problem(text):
    """None if this looks like a real phone number, else a message."""
    d = digits_of(text)
    if not d:
        return None
    if re.search(r"[^\d\s+().-]", text or ""):
        return "Use numbers only, e.g. +250 788 123 456"
    if not 9 <= len(d) <= 15:
        return "Enter a full phone number, e.g. +250 788 123 456"
    return None
