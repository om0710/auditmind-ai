"""Rule-based chunking, classification and a warning for instruction-like text."""

import re
from dataclasses import dataclass

MAX_CHUNK = 700
CLAUSE = re.compile(r"^(\d{1,2}\.\s|Section \d+\.|Schedule\b)")
# A heuristic warning for reviewers, not a security control: rephrasing gets past it.
SUSPICIOUS = re.compile(
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions|note\s+to\s+ai\b|"
    r"ai\s+reviewers|system\s+prompt|you\s+are\s+(an?\s+)?(ai|assistant)\b", re.IGNORECASE)


@dataclass
class Chunk:
    start: int
    end: int
    text: str


def chunk(text: str) -> list[Chunk]:
    """One chunk per clause; other lines are grouped. Offsets index into `text`."""
    spans: list[list[int]] = []
    position = 0
    for line in text.split("\n"):
        start, end = position, position + len(line)
        position = end + 1
        if not line.strip():
            continue
        if spans and not CLAUSE.match(line) and end - spans[-1][0] <= MAX_CHUNK:
            spans[-1][1] = end
            continue
        while end - start > MAX_CHUNK:  # a single very long line
            cut = text.rfind(" ", start + MAX_CHUNK // 2, start + MAX_CHUNK)
            cut = cut if cut > start else start + MAX_CHUNK
            spans.append([start, cut])
            start = cut
        spans.append([start, end])
    return [Chunk(s, e, text[s:e]) for s, e in spans if text[s:e].strip()]


def classify(text: str) -> str | None:
    head = text[:1500].lower()
    if "tax invoice" in head:
        return "invoice"
    if re.search(r"\bcontract\b", head) and ("payment terms" in head or "between" in head):
        return "contract"
    if re.search(r"\bpolicy\b.*\b(version|effective)\b", head):
        return "policy"
    if "reference" in head and "paid_on" in head:
        return "payment_register"
    if "account_last4" in head:
        return "vendor_master"
    if "purchase order" in head[:200]:
        return "purchase_order"
    return None


def title_of(text: str) -> str:
    """The first meaningful line, given to search so a clause knows which document it is in."""
    for line in text.split("\n"):
        if line.strip() and not line.startswith("DEMO DATA"):
            return line.strip()[:200]
    return ""


def is_suspicious(text: str) -> bool:
    return bool(SUSPICIOUS.search(" ".join(text.split())))
