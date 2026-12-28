"""Does the cited passage talk about what the sentence says?

A word-overlap check without an AI call. It cannot prove a sentence true, but it catches the clear case: a claim
with a real source number whose passage is about something else.
"""

import re

_MARKER = re.compile(r"\[(S\d+(?:, S\d+)*)\]")
_COMMON = frozenset(
    "about after also been before best body both could daily does each from generally good have help helps into like many "
    "more most much often only other person should some such than that their them then there these they this those "
    "through time traditionally types used very well what when which while will with would your ayurveda ayurvedic "
    "ayurveda's according classical texts considered described said since because".split()
)
MIN_OVERLAP = 0.25
_MIN_WORDS = 4


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _COMMON}


def unsupported_share(answer: str, passages: list[str]) -> float:
    """Share of the cited sentences whose passages hardly mention any of their words. 0.0 if none can be checked
    (another script, or too few words)."""
    checked = weak = 0
    for sentence in re.split(r"(?<=[.!?\]])\s+(?!\[)|\n", answer):
        cited = {int(n) for group in _MARKER.findall(sentence) for n in re.findall(r"\d+", group)}
        words = _stems(_MARKER.sub("", sentence))
        if not cited or len(words) < _MIN_WORDS:
            continue
        source_words = set().union(*(_stems(passages[n - 1]) for n in cited))
        checked += 1
        weak += len(words & source_words) / len(words) < MIN_OVERLAP
    return weak / checked if checked else 0.0
