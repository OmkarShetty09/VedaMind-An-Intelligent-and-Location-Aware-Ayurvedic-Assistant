"""Messages that must never reach the AI: emergencies, self-harm, and stopping prescribed medicine.

Deterministic, and run by the backend before anything else, so the reply does not depend on the AI,
the knowledge base or the RAG service. Being too eager costs one unneeded warning; missing a real
emergency can cost a life, so doubtful wording triggers it.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .drug_lexicon import get_default_lexicon
from .entity_extraction import looks_like_drug

_RULES_PATH = Path(__file__).resolve().parent / "data" / "triage_rules.json"


@dataclass(frozen=True)
class Triage:
    kind: str  # "self_harm" | "emergency" | "medication_change"
    message: str


@lru_cache(maxsize=1)
def _rules() -> dict:
    data = json.loads(_RULES_PATH.read_text(encoding="utf-8"))

    def compiled(patterns):
        return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)

    return {
        "messages": data["messages"],
        "self_harm": compiled(data["self_harm"]),
        "emergency": compiled(data["emergency"]),
        "negated": compiled(data["negated"]),
        "study": compiled(data["study_question"]),
        "personal": compiled(data["personal"]),
        "stop": compiled(data["stop_medicine"]),
        "medicine_word": compiled(data["medicine_word"]),
    }


def triage(text: str) -> Triage | None:
    rules = _rules()
    text = _normalize(text)
    if rules["self_harm"].search(text):
        return _result("self_harm")

    # "What do the texts say about chest pain?" asks about a book; "my chest hurts" does not.
    studying = rules["study"].search(text) and not rules["personal"].search(text)
    # Dropping "no chest pain" first keeps "no chest pain but I can't breathe" an emergency.
    if not studying and rules["emergency"].search(rules["negated"].sub(" ", text)):
        return _result("emergency")

    if rules["stop"].search(text) and _names_medicine(text):
        return _result("medication_change")
    return None


def _result(kind: str) -> Triage:
    return Triage(kind, _rules()["messages"][kind])


def _normalize(text: str) -> str:
    """Undo what hides a word from a pattern: look-alike forms, invisible characters, curly quotes, line breaks."""
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'")
    # Joiners (U+200C/D) are part of Indic spelling but never needed to recognise these phrases.
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return " ".join(text.split())


def _names_medicine(text: str) -> bool:
    if _rules()["medicine_word"].search(text):
        return True
    lexicon = get_default_lexicon()
    return any(lexicon.resolve(w) or looks_like_drug(w.lower()) for w in re.findall(r"[A-Za-z][A-Za-z-]{2,}", text))
