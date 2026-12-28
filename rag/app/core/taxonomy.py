"""The topics the knowledge base should cover (data/taxonomy.json), and which of them a text is about."""

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from app.config import get_settings


@dataclass(frozen=True)
class Topic:
    id: str  # "A.10"
    label: str
    domain: str
    pattern: re.Pattern  # any of its terms, in any spelling
    names: tuple[tuple[str, re.Pattern], ...]  # (spelling the texts use, its other spellings and translations)


def _fold(text: str) -> str:
    """Lower case without accents, so "Prakṛti" is "prakrti". Vowel signs of Indian scripts stay."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not "\u0300" <= c <= "\u036f").lower()


def _pattern(terms: list[str]) -> re.Pattern:
    # \w does not cover the vowel signs of Indian scripts, hence the explicit range. Kannada glues its case
    # endings to the word, so there only the start has to match.
    words = [
        re.escape(term) + ("" if "\u0c80" <= term[0] <= "\u0cff" else r"(?![\w\u0900-\u0dff])")
        for term in sorted(map(_fold, terms), key=len, reverse=True)
    ]
    return re.compile(rf"(?<![\w\u0900-\u0dff])(?:{'|'.join(words)})")


@lru_cache(maxsize=1)
def topics() -> tuple[Topic, ...]:
    data = json.loads((get_settings().data_dir / "taxonomy.json").read_text(encoding="utf-8"))
    return tuple(
        Topic(
            id=t["id"],
            label=t["label"],
            domain=domain["label"],
            pattern=_pattern([spelling for name, others in t["terms"].items() for spelling in (name, *others)]),
            names=tuple((name, _pattern(others)) for name, others in t["terms"].items() if others),
        )
        for domain in data["domains"]
        for t in domain["topics"]
    )


def topics_of(text: str, title: str = "") -> list[str]:
    """Ids of the topics a passage is about: named in its title, or at least twice in its text."""
    text, title = _fold(text), _fold(title)
    return [t.id for t in topics() if t.pattern.search(title) or len(t.pattern.findall(text)) >= 2]


def search_names(question: str) -> list[str]:
    """Names to search as well, for terms the question spells differently from the texts ("ದಿನಚರ್ಯ", "prakruti")."""
    question = _fold(question)
    return list(dict.fromkeys(name for t in topics() for name, others in t.names if others.search(question)))
