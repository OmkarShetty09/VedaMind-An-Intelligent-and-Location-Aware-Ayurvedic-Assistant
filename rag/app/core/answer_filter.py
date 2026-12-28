"""Deterministic clean-up of the model's text before the user sees any of it.

The prompt tells the model to cite only the passages it was given and never to give doses. Prompts are requests,
so these rules are also enforced here, one sentence at a time so that the answer still streams.
"""

import re
from dataclasses import dataclass, field

from app.metrics import OUTPUT_EDITS

DOSE_REMOVED = "(amount left out: ask a practitioner)"
MEDICINE_ADVICE_REPLACED = "Please don't change a prescribed medicine without talking to the doctor who prescribed it."

# "[S1]", "[S1, S3]", "[S1][S2]"; some models write their own brackets: "【S1】", "【S1†source】".
_MARKER = re.compile(r"[\[【]\s*(S\d+(?:\s*[,;&]\s*S?\d+)*)(?:†[^\]】]*)?\s*[\]】]", re.IGNORECASE)
_NUMBER = r"(?:\d+(?:[.,/]\d+)?|one|two|three|four|five|six|half(?:\s+an?)?|a\s+quarter|quarter)"
_UNIT = (
    r"(?:mcg|µg|mg|milligrams?|g|gm|gms|grams?|ml|millilit(?:re|er)s?|tsp|teaspoon(?:ful)?s?|tbsp|tablespoon(?:ful)?s?"
    r"|drops?|tablets?|capsules?|pills?|ratti|masha|tola|ग्राम|मिलीग्राम|मिली|चम्मच|बूंद|ಗ್ರಾಂ|ಚಮಚ|ಹನಿ)"
)
_DOSE = re.compile(rf"\b{_NUMBER}(?:\s*(?:-|–|to|or)\s*{_NUMBER})?[\s-]*{_UNIT}(?![\w\u0900-\u0CFF])", re.IGNORECASE)
_MEDICINE_ADVICE = re.compile(
    r"\b(?:stop|discontinue|quit|skip|reduce|lower|replace|increase|double)\s+(?:taking\s+|using\s+)?(?:your|the|all)\s+"
    r"(?:\w+\s+){0,3}(?:medicines?|medications?|tablets?|insulin|prescriptions?|drugs?|dose|dosage)\b",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"\b(?:not|never|without|avoid|before|unless|don'?t|doesn'?t|shouldn'?t|cannot|can'?t)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?।\n])\s+|\n")
_LONGEST_HELD = 600


@dataclass
class AnswerFilter:
    """Feed it the model's text; it returns the text that is ready to show."""

    sources: int
    cited: set[int] = field(default_factory=set)
    edits: dict[str, int] = field(default_factory=dict)
    _held: str = ""

    def feed(self, text: str) -> str:
        self._held += text
        ends = [m.end() for m in _SENTENCE_END.finditer(self._held)]
        cut = ends[-1] if ends else 0
        if not cut and len(self._held) > _LONGEST_HELD:
            cut = self._held.rfind(" ", 0, len(self._held) - 60) + 1  # keep enough to not cut a marker or a dose
        ready, self._held = self._held[:cut], self._held[cut:]
        return self._clean(ready)

    def flush(self) -> str:
        ready, self._held = self._held, ""
        return self._clean(ready)

    def _clean(self, text: str) -> str:
        if not text:
            return ""
        text = _MARKER.sub(self._keep_real_sources, text)
        text = _DOSE.sub(lambda _m: self._edit("dose", DOSE_REMOVED), text)
        if _MEDICINE_ADVICE.search(text):
            pieces = re.split(r"(?<=[.!?।])(\s+)", text)
            text = "".join(
                self._edit("medicine_advice", MEDICINE_ADVICE_REPLACED)
                if _MEDICINE_ADVICE.search(p) and not _NEGATED.search(p) else p
                for p in pieces
            )
        return text

    def _keep_real_sources(self, match: re.Match) -> str:
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
        real = [n for n in dict.fromkeys(numbers) if 1 <= n <= self.sources]
        self.cited.update(real)
        if len(real) < len(set(numbers)):
            self._edit("invented_citation", "")
        return f"[{', '.join(f'S{n}' for n in real)}]" if real else ""

    def _edit(self, kind: str, replacement: str) -> str:
        self.edits[kind] = self.edits.get(kind, 0) + 1
        OUTPUT_EDITS.labels(kind).inc()
        return replacement


def clean(text: str, sources: int) -> tuple[str, set[int]]:
    """A complete answer in one go: (text to show, numbers of the sources it cites)."""
    answer_filter = AnswerFilter(sources)
    return answer_filter.feed(text) + answer_filter.flush(), answer_filter.cited
