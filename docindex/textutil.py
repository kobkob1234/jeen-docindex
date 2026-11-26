"""Small text helpers shared by extraction and chunking."""

import re

TERMINAL = (".", "!", "?", ":", ";", ",")
BULLET = re.compile(r"^[•·▪◦*\-–]\s")
MAX_HEADING_CHARS = 80
MAX_HEADING_WORDS = 10


def is_heading(line: str) -> bool:
    """Short line with no sentence punctuation, e.g. 'Login issues' or '2. Billing'."""
    line = line.strip()
    if not line or "\n" in line or len(line) > MAX_HEADING_CHARS:
        return False
    if line.endswith(TERMINAL) or "|" in line or BULLET.match(line):
        return False
    if len(line.split()) > MAX_HEADING_WORDS:
        return False
    return any(ch.isalpha() for ch in line)
