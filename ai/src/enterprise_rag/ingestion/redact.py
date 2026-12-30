"""Mask personal data before anything is stored.

A rule-based first version: email addresses, phone numbers, US social security
numbers and payment card numbers. It does not catch names or addresses; a
model-based detector (Microsoft Presidio) is a later experiment, measured for
what it catches and what it costs in ingestion time and retrieval quality.
"""

import re
from collections import Counter
from typing import Protocol


class Redactor(Protocol):
    def redact(self, text: str) -> tuple[str, Counter[str]]: ...


_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
_PHONE = re.compile(
    r"(?<![\w.-])(?:\+?\d{1,2}[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])"
)
_CARD = re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])")


def _luhn_ok(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


class RegexRedactor:
    def redact(self, text: str) -> tuple[str, Counter[str]]:
        counts: Counter[str] = Counter()

        def replace(kind: str):
            def _sub(_match: re.Match[str]) -> str:
                counts[kind] += 1
                return f"[{kind}]"

            return _sub

        def card(match: re.Match[str]) -> str:
            # The checksum keeps order numbers and other long IDs untouched.
            if not _luhn_ok(match.group()):
                return match.group()
            counts["CARD"] += 1
            return "[CARD]"

        text = _EMAIL.sub(replace("EMAIL"), text)
        text = _CARD.sub(card, text)
        text = _SSN.sub(replace("SSN"), text)
        text = _PHONE.sub(replace("PHONE"), text)
        return text, counts


class NoRedactor:
    def redact(self, text: str) -> tuple[str, Counter[str]]:
        return text, Counter()
