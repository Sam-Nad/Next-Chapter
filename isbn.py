"""Normalize and validate ISBNs for matching across sources."""
import re


def canonical_isbn(value):
    """Return a checksum-valid ISBN-13, including converted ISBN-10 values."""
    code = re.sub(r"[\s-]", "", value or "").upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", code):
        digit = 10 if code[-1] == "X" else int(code[-1])
        if (sum(int(char) * (10 - index) for index, char in enumerate(code[:9])) + digit) % 11:
            return None
        payload = "978" + code[:9]
        return payload + str((-isbn13_sum(payload)) % 10)
    if re.fullmatch(r"97[89][0-9]{10}", code) and isbn13_sum(code) % 10 == 0:
        return code
    return None


def isbn13_sum(code):
    return sum(int(char) * (1 if index % 2 == 0 else 3) for index, char in enumerate(code))
