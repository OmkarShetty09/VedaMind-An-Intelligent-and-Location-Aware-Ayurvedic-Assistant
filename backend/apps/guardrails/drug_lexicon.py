"""Drug name resolution backed by the DrugAlias table (cached like the herb AliasGraph)."""

import difflib

from .alias_graph import indic_stem_match, normalize
from .constants import DRUG_FUZZY_MIN_LENGTH, DRUG_FUZZY_THRESHOLD
from .models import DrugAlias


class DrugLexicon:
    def __init__(self, rows: list[DrugAlias] | None = None):
        self._canonical: dict[str, str] = {}
        self._classes: dict[str, set[str]] = {}
        for row in rows or []:
            alias, canonical = normalize(row.alias), normalize(row.canonical)
            self._canonical[alias] = canonical
            self._classes.setdefault(canonical, set()).update(c.lower() for c in (row.classes or []))
        self._long_aliases = [a for a in self._canonical if len(a) >= DRUG_FUZZY_MIN_LENGTH]

    @staticmethod
    def build_from_db() -> "DrugLexicon":
        return DrugLexicon(list(DrugAlias.objects.all()))

    def resolve(self, token: str) -> str | None:
        """Canonical drug/class name for a token, or None if it is not a known drug.

        Close misspellings of a long drug name resolve to it: people type "warfrin", and treating
        that as "not a medicine" is the one failure the safety check must not make. Short names
        are matched exactly, because at four or five letters an ordinary word is too easy a match.
        """
        key = normalize(token)
        exact = self._canonical.get(key)
        if exact is None:
            stem = indic_stem_match(key, self._canonical)
            exact = self._canonical[stem] if stem else None
        if exact is not None or len(key) < DRUG_FUZZY_MIN_LENGTH:
            return exact
        near = difflib.get_close_matches(key, self._long_aliases, n=1, cutoff=DRUG_FUZZY_THRESHOLD)
        return self._canonical[near[0]] if near else None

    def resolve_exact(self, phrase: str) -> str | None:
        """Exact name only, for phrases such as "blood thinner"."""
        return self._canonical.get(normalize(phrase))

    def classes_for(self, drug: str) -> set[str]:
        return set(self._classes.get(normalize(drug), set()))

    def class_map(self) -> dict[str, set[str]]:
        return {drug: set(classes) for drug, classes in self._classes.items()}

    def __bool__(self) -> bool:
        return bool(self._canonical)


_DEFAULT: DrugLexicon | None = None


def get_default_lexicon() -> DrugLexicon:
    global _DEFAULT
    if not _DEFAULT:  # also rebuild when empty (built before seed_demo_data ran)
        _DEFAULT = DrugLexicon.build_from_db()
    return _DEFAULT


def reset_lexicon_cache() -> None:
    global _DEFAULT
    _DEFAULT = None
