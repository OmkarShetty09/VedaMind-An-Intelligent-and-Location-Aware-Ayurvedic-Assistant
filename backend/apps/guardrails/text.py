"""One way of reading names, shared by the herb graph, the drug lexicon and the tokenizer.

If two of them normalised differently, a name could be stored one way and looked up another.
"""

import re
import unicodedata

# Scripts the vocabulary has names in. A Hindi word is a run of letters and vowel signs, which `\w` splits.
_WORD = re.compile(r"[A-Za-z]{3,}|[\u0900-\u0963\u0970-\u097F]{2,}|[\u0C80-\u0CFF]{2,}")
_SPACED_OUT = re.compile(r"\b(?:[A-Za-z][ .\-_*]){3,}[A-Za-z]\b")  # "w a r f a r i n"
_READABLE = ("LATIN", "DEVANAGARI", "KANNADA", "GREEK")


def fold(text: str) -> str:
    """Drop accents and invisible characters: "Aśvagandhā" -> "Asvagandha", "war<zero-width>farin" -> "warfarin"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")


def normalize(text: str) -> str:
    """The key a name is stored and looked up under. A hyphen separates words; other punctuation is dropped."""
    text = fold(text).lower().replace("-", " ")
    return " ".join("".join(c for c in text if c.isalnum() or c.isspace() or unicodedata.category(c)[0] == "M").split())


def tokenize(text: str) -> list[str]:
    text = _SPACED_OUT.sub(lambda m: re.sub(r"[ .\-_*]", "", m.group()), fold(text))
    text = re.sub(r"['\u2019]", "", text)  # "St John's wort" is stored as "johns wort"
    return _WORD.findall(text)


def unreadable_words(text: str) -> list[str]:
    """Words in a script the vocabulary has no names in. A herb or medicine could be hiding there, so they are
    reported as unclear. Also catches look-alike letters from another alphabet inside a Latin word."""
    words = []
    for word in re.findall(r"[^\W\d_]+", fold(text)):
        foreign = [c for c in word if not unicodedata.name(c, "").startswith(_READABLE)]
        if len(foreign) >= 2 or (foreign and len(word) > len(foreign)):
            words.append(word)
    return words
