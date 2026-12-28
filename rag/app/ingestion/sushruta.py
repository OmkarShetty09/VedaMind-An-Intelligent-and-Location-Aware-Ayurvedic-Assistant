"""Build a corpus from K. L. Bhishagratna's English Sushruta Samhita (Calcutta, 1907-1916), now in the public domain.

    python -m app.ingestion.sushruta [--from DIR]

data/raw/sushruta_bhishagratna/selection.json names the chapters. This script downloads the Internet Archive's text of
the scanned volumes (or reads <item>.txt from DIR), cuts out those chapters, repairs common scanning errors, drops
passages that give amounts of medicines or are too damaged to read, and writes source.md and chapters.json.
"""

import argparse
import html
import json
import re
from pathlib import Path

import httpx

from app.config import get_settings

CORPUS = "sushruta_bhishagratna"
_OPENING = re.compile(r"Now,? ?(?:\S{1,4} ){1,2}?sh[ia!]+ll? (?:discuss|discourse|describe the C)")
_BOUNDARY = re.compile(
    r"(?m)^ ?CHAPTE[RB] +\S+ ?\.? *$|Now,? (?:\S{1,4} )?sh[ia!]+ll?\s+(?:discuss|describe|discourse\s+on\.?)\s+(?:the|cases)\s+"
    r"(?:\S{0,2} ?chapter|.{0,14}medical|curative|S.{0,4}ri ?ram|.{0,2}Nid|rules|treatment|mode|subject|of rat)", re.I
)
_FORMULA = re.compile(r"^(?:[^.]{0,40}\s)?Now,? (?:\S{1,4} )?sh[ia!]+ll? .{20,330}?\) ?[.,:;]*\s*(?:[ir1T]\. ?)?", re.S)
_PAGE_HEADER = re.compile(r"SUS[HI]+RUTA|SAM[HI]+TA|S[UO]TRAS|NID.NA ?STH|S.{0,2}R[IA]RA ?STH|CHIKITSI|KALPA ?S|UTTARA|\bCh[ai!]+[pi]s?[.,>]", re.I)
_RECIPE = re.compile(
    r"\b(?:palas?|tolas?|karshas?|prasthas?|m[aád]sh?as?|drachms?|ounces?|grains weight|kudavas?|[aá]dhakas?|dronas?|"
    r"prasritas?|seers?|decoction|plasters?|powdered|pulverised|should be (?:taken|prescribed|administered|boiled|cooked)|"
    r"parts? of (?:clarified butter|oil|honey))\b", re.I
)
# What the scanner makes of the book's bold type and Sanskrit accents. Search needs the usual spelling.
_REPAIRS = [
    (r"\b(?:l|I)(?:YI|VI|W)(?=[a-z])", "M"),
    (r"(?:\bS|\bs)['\u2019](?=[a-z])", "Sh"),
    (r"\^(?=[a-z])", "Sh"),
    (r"(?<=[a-z])s['\u2019](?=[a-rt-z])", "sh"),
    (r"\bVShyus?\b", "Vayu"),
    (r"\barc\b", "are"),
    (r"\bihe\b", "the"),
    (r"\bV[adis]y[uiy]s?\b|\bV[^\w\s]yu\b", "Vayu"),
    (r"\bV[adis]ta(ja)?\b", r"Vata\1"),
    (r"\b[NX][ia]d[adAi]n[ai]*m?\b", "Nidana"),
    (r"\bPittam\b", "Pitta"),
    (r"\bKapha[mh]\b", "Kapha"),
    (r"\bDh[da]tus\b", "Dhatus"),
    (r"\bS['\u2019]?[dl]ek?shm[dal]\b|\bShleshm[dal]\b", "Shleshma"),
    (r"\bfcet", "foet"),
    (r"\bwc\b|\bvvc\b", "we"),
    (r"\s*[\*\u2020\u2021]+", " "),
    (r" +([,.;:)])", r"\1"),
]


def repair(text: str) -> str:
    for pattern, new in _REPAIRS:
        text = re.sub(pattern, new, text)
    return re.sub(r"\s+", " ", text).strip()


def readable(paragraph: str) -> bool:
    """Whether the scan is good enough to quote: hardly any letters, digits and signs mixed up inside words."""
    words = paragraph.split()
    if len(words) < 12:
        return False
    odd = sum(bool(re.search(r"[a-z][A-Z^#<>|=~{}\\0-9]|[^\x00-\u024f\u2013-\u201d]|^[^\w\s(\"'\u201c\u2014-]\w", w)) for w in words)
    single = sum(len(w) == 1 and w.isalpha() and w not in "aAIOi" for w in words)
    return (odd + single) / len(words) < 0.06


def paragraphs(raw: str) -> list[str]:
    """Running text without page headers and footnotes, joined across line and page breaks."""
    blocks: list[str] = []
    for block in re.split(r"\n\s*\n", raw):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        lines = [x for x in lines if not (len(x) < 75 and _PAGE_HEADER.search(x) and re.search(r"[A-Z]{4}|\]|\[", x))]
        if not lines or re.match(r"[\*\u2020\u2021]", lines[0]) or all(re.fullmatch(r"[\divxlj. -]+", x) for x in lines):
            continue
        text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", " ".join(lines))
        if blocks and (text[0].islower() or not re.search(r"[.:;)\u201d\"!?*]$|\d$", blocks[-1])):
            blocks[-1] = re.sub(r"(?<=[a-z])- (?=[a-z])", "", f"{blocks[-1]} {text}")
        else:
            blocks.append(text)
    return [repair(b) for b in blocks]


def sentences_without_recipes(paragraph: str) -> str:
    """The paragraph without the sentences that say how much of what to take or apply."""
    parts = re.split(r"(?<=[a-z)][.;]) (?=[A-Z])", paragraph)
    return " ".join(p for p in parts if not _RECIPE.search(p) and not p.startswith("Thus ends"))


def chapter_text(volume: str, opening: str) -> str:
    """The chapter whose first sentence contains `opening`, up to the next chapter."""
    phrase = re.compile(r"\s+".join(re.escape(word) for word in opening.split()))
    for start in _OPENING.finditer(volume):
        if phrase.search(volume[start.start() : start.start() + 330]):
            end = _BOUNDARY.search(volume, start.end() + 400)
            raw = volume[start.start() : end.start() if end else len(volume)]
            break
    else:
        raise ValueError(f"no chapter opens with {opening!r}")
    kept = [sentences_without_recipes(p) for p in paragraphs(raw)]
    if kept:
        kept[0] = _FORMULA.sub("", kept[0])  # "Now we shall discourse on the chapter which deals with ..."
    return "\n\n".join(p for p in kept if readable(p))


def download(item: str) -> str:
    page = httpx.get(f"https://archive.org/stream/{item}/{item}_djvu.txt", timeout=120)
    page.raise_for_status()
    match = re.search(r"<pre>(.*?)</pre>", page.text, re.S)
    if not match:
        raise ValueError(f"archive.org has no text for {item}")
    return html.unescape(match[1])


def build(corpus_dir: Path, folder: Path | None = None) -> list[tuple[str, int]]:
    """Writes the corpus and returns (chapter, words) for each. Writes nothing if a chapter is missing."""
    selection = json.loads((corpus_dir / "selection.json").read_text(encoding="utf-8"))
    volumes = {}
    for number, item in selection["volumes"].items():
        text = (folder / f"{item}.txt").read_text(encoding="utf-8") if folder else download(item)
        volumes[int(number)] = re.sub(r" +", " ", text)
    out, chapters, sizes = [], {}, []
    for c in selection["chapters"]:
        text = chapter_text(volumes[c["volume"]], c["opening"])
        title = f"{c['section']} {c['number']}: {c['title']}"
        item = selection["volumes"][str(c["volume"])]
        out.append(f"# {title}\n\n{text}\n")
        sizes.append((title, len(text.split())))
        chapters[title] = {
            "url": f"https://archive.org/details/{item}",
            "license": "Public domain",
            "citation": f"Bhishagratna KL (transl.), Sushruta Samhita, vol. {c['volume']}, {c['section']} ch. {c['number']}",
        }
    (corpus_dir / "source.md").write_text("\n".join(out), encoding="utf-8")
    (corpus_dir / "chapters.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="folder", type=Path, help="folder with <item>.txt files already downloaded")
    args = parser.parse_args()
    sizes = build(get_settings().data_dir / "raw" / CORPUS, args.folder)
    for title, words in sizes:
        print(f"{words:6} words  {title}")
    print(f"{len(sizes)} chapters, {sum(w for _, w in sizes)} words")


if __name__ == "__main__":
    main()
