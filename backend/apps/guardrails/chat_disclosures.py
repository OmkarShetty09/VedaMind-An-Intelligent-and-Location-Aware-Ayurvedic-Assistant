"""What the user told us about themselves in the chat rather than on their profile.

Deterministic and deliberately cautious: any medicine the user names counts as theirs, even inside
a question ("can I take ginger with warfarin?"), unless they plainly say they do not take it.
"""

import re

from .alias_graph import get_default_graph
from .entity_extraction import extract_entities

_NOT = r"(?:not|never|no longer|don'?t|do not|didn'?t|isn'?t|aren'?t)"
# "I'm not on warfarin", "I don't take aspirin or ibuprofen any more". The name must be followed by
# the end of the clause, so "I don't take warfarin with food" still counts as taking it.
_NEGATED = re.compile(
    rf"\b{_NOT}\s+(?:currently\s+)?(?:on|taking|take|using|use)\s+(?:any\s+|the\s+)?"
    r"((?:[a-z][a-z\-]*)(?:\s*(?:,|\bor\b|\bnor\b)\s*(?:[a-z][a-z\-]*))*)"
    r"(?=\s*(?:$|[.,;!?\n]|(?:any\s?more|now|currently|but|and)\b))",
    re.IGNORECASE,
)
_PREGNANT = re.compile(r"\b(?:pregnan(?:t|cy)|breast-?\s?feeding)\b", re.IGNORECASE)
_NOT_PREGNANT = re.compile(
    r"\b(?:not|never been|isn'?t|aren'?t)\s+(?:currently\s+)?(?:pregnant|breast-?\s?feeding)"
    r"(?:\s+(?:or|nor)\s+(?:pregnant|breast-?\s?feeding))?",
    re.IGNORECASE,
)


def _plain(text: str | None) -> str:
    return (text or "").replace("\u2019", "'")


def medications_in_chat(user_turns: list[str]) -> list[str]:
    """Canonical names of the medicines in the user's own messages (oldest first).

    A later "I don't take X" withdraws an earlier mention; a later mention restores it.
    """
    graph = get_default_graph()
    found: dict[str, None] = {}
    for turn in user_turns:
        text = _plain(turn)
        for match in _NEGATED.finditer(text):
            for drug in extract_entities(match.group(1), graph).drugs:
                found.pop(drug.canonical, None)
        for drug in extract_entities(_NEGATED.sub(" ", text), graph).drugs:
            found[drug.canonical] = None
    return list(found)


def pregnancy_in_chat(user_turns: list[str]) -> bool:
    """True once the user mentions pregnancy or breastfeeding, unless they later say they are not."""
    state = False
    for turn in user_turns:
        text = _plain(turn)
        if _NOT_PREGNANT.search(text):
            state = False
            text = _NOT_PREGNANT.sub(" ", text)
        state = state or bool(_PREGNANT.search(text))
    return state
