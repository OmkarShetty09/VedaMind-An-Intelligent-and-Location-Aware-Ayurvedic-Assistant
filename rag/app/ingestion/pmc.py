"""Build a corpus from open-access journal articles in PubMed Central's public archive on AWS.

    python -m app.ingestion.pmc ayurveda_journals [--check]

data/raw/<corpus>/articles.json lists the articles by PMC id, chosen by hand. This script downloads each one,
refuses it unless its licence allows reuse with changes, it has not been retracted and its text is readable, and
writes source.md (one chapter per article) and chapters.json (the citation, link and licence of each chapter).
Nothing is indexed until `python -m app.ingestion` runs. --check only reports what would change.

A corpus whose articles.json says "local_only": true takes articles that may be read and used privately, but whose
text may not be passed on in changed form or that state no licence. Its source.md and chapters.json are ignored by
git: only the list of articles is shared, and everyone builds the text for themselves.

https://registry.opendata.aws/ncbi-pmc. Source: NIH/NLM; NLM does not endorse this product.
"""

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.config import get_settings

ARCHIVE = "https://pmc-oa-opendata.s3.amazonaws.com"
# Chunks are changed copies, so NoDerivatives (ND) articles are out, and so are ones released for text mining only.
ALLOWED_LICENSES = {"CC0", "CC BY", "CC BY-SA", "CC BY-NC", "CC BY-NC-SA"}
LOCAL_ONLY_LICENSES = {"CC BY-ND", "CC BY-NC-ND", None}
KINDS = {
    "review": "journal review",
    "concept": "journal article on classical concepts",
    "clinical": "clinical study",
    "medical": "medical review",
}
_SKIPPED_TAGS = {"table-wrap", "fig", "xref", "disp-formula", "inline-formula", "supplementary-material", "fn", "ref-list"}
_SKIPPED_SECTIONS = re.compile(
    r"acknowledg|conflict|funding|author contrib|reference|abbreviation|data availab|ethic|supplement|disclosure|"
    r"search strateg|declaration|footnote|publisher", re.I
)
# Protocols list doses and preparations that nobody should copy from a chat.
_TRIAL_DETAIL = re.compile(r"method|material|treatment|intervention|posology|dose|dosage|schedule|criteria|assessment|observation|result", re.I)
_AMOUNT = r"\d[\d.,\u2013-]*\s?(?:mg|g|gm|gms|grams?|ml|m[lL]|drops|tablets?|capsules?|tolas?|ratti|masha)\b"
_DOSE = re.compile(
    rf"\b(?:dos(?:e|age|es)|administ\w+)\b.*{_AMOUNT}|{_AMOUNT}\)?\s?/\s?day|{_AMOUNT}.*\b(?:daily|twice|thrice|times|a day|per day|/day|morning|evening|bedtime|"
    rf"night|b\.?d|t\.?d\.?s|q\.?i\.?d|for \w+ (?:days|weeks|months))\b", re.I
)
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "vis", "with"}


class Unusable(Exception):
    """The article may not or cannot be used; the message says why."""


def text_of(node) -> str:
    """Text without tables, figures and reference numbers."""
    if node is None:
        return ""
    parts = [node.text or ""]
    for child in node:
        if child.tag not in _SKIPPED_TAGS:
            parts.append(text_of(child) if child.tag != "break" else " ")
        parts.append(child.tail or "")
    text = re.sub(r"\s+", " ", "".join(parts)).strip()
    return re.sub(r"\s*\[\s*(?:[,;\u2013-]\s*)*\]", "", text)  # brackets left behind by removed references


def without_doses(line: str) -> str:
    """The paragraph without the sentences that say how much of a preparation was taken."""
    return " ".join(x for x in re.split(r"(?<=[a-z)\]][.;]) (?=[A-Z])", line) if not _DOSE.search(x))


def tidy_title(title: str) -> str:
    title = title.strip(" .*")
    if title.upper() != title:
        return title
    words = title.lower().split()
    return " ".join(
        w if i and w in _SMALL else re.sub(r"[^\W\d_]", lambda m: m.group().upper(), w, count=1)
        for i, w in enumerate(words)
    )


def _paragraphs(section, skip) -> list[str]:
    """Paragraphs of a section in reading order, with '## ' before each titled subsection."""
    out: list[str] = []
    for child in section:
        if child.tag == "sec":
            heading = text_of(child.find("title"))
            if heading and (_SKIPPED_SECTIONS.search(heading) or (skip and skip.search(heading))):
                continue
            inner = _paragraphs(child, skip)
            if inner:
                out += ([f"## {heading}"] if heading else []) + inner
        elif child.tag == "list":
            out += [f"- {t}" for t in (text_of(item) for item in child.iter("list-item")) if t]
        elif child.tag in ("p", "disp-quote") and (text := text_of(child)):
            out.append(text)
    return out


def article(xml: bytes, meta: dict, kind: str, *, local_only: bool = False) -> tuple[str, str, dict]:
    """(chapter title, chapter text, chapter information) of one article."""
    if meta.get("is_retracted"):
        raise Unusable("retracted")
    if meta.get("license_code") not in (ALLOWED_LICENSES | LOCAL_ONLY_LICENSES if local_only else ALLOWED_LICENSES):
        raise Unusable(f"licence {meta.get('license_code')} does not allow changed copies")
    root = ElementTree.fromstring(xml)
    if re.search(r"retract", root.get("article-type", ""), re.I):
        raise Unusable("a retraction notice")
    skip = _TRIAL_DETAIL if kind == "clinical" else None
    abstract = root.find(".//article-meta/abstract")
    body = root.find("body")
    lines = []
    if abstract is not None and (summary := _paragraphs(abstract, skip) or [text_of(abstract)]):
        lines += ["## Summary", *(s.replace("## ", "") if s.startswith("## ") else s for s in summary)]
    if body is not None:
        full = _paragraphs(body, skip)
        # Scanned articles have their whole text directly in <body>, without paragraphs.
        lines += full or [text_of(body)]
    if kind != "medical":  # there an amount is a warning, such as how much liquorice is too much
        lines = [without_doses(line) for line in lines]
    text = "\n\n".join(line for line in lines if line)
    words = text.split()
    if len(words) < 250:
        raise Unusable(f"only {len(words)} words of text")
    glued = sum(len(w) > 24 and w.isalpha() for w in words) / len(words)
    if glued > 0.004:
        raise Unusable(f"badly scanned: {glued:.1%} of its words run together")

    journal, year = meta["citation"].split(".")[0], re.search(r"\b(19|20)\d\d\b", meta["citation"]).group()
    title = tidy_title(text_of(root.find(".//article-title")) or meta["title"])
    authors = [
        " ".join(filter(None, [text_of(n.find("given-names")), text_of(n.find("surname"))]))
        for n in root.findall(".//article-meta/contrib-group/contrib[@contrib-type='author']/name")
    ]
    return f"{title} ({journal}, {year})", text, {
        "pmcid": meta["pmcid"],
        "doi": meta.get("doi") or "",
        "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{meta['pmcid']}/",
        "citation": meta["citation"],
        "authors": authors,
        "license": meta.get("license_code") or "No licence stated: private use only",
        "evidence_level": KINDS[kind],
    }


def fetch(http: httpx.Client, pmcid: str) -> tuple[bytes, dict]:
    key = f"{pmcid}.1/{pmcid}.1"
    meta, xml = http.get(f"{ARCHIVE}/{key}.json"), http.get(f"{ARCHIVE}/{key}.xml")
    if meta.status_code in (403, 404):
        raise Unusable("not in the open-access archive")
    meta.raise_for_status()
    xml.raise_for_status()
    return xml.content, meta.json()


def build(corpus_dir: Path, *, check: bool = False) -> tuple[int, list[str]]:
    """Returns (articles kept, reasons for the ones left out). Writes nothing if a download fails."""
    selection = json.loads((corpus_dir / "articles.json").read_text(encoding="utf-8"))
    wanted, local_only = selection["articles"], selection.get("local_only", False)

    def one(item):
        try:
            xml, meta = fetch(http, item["pmcid"])
            return article(xml, meta, item["kind"], local_only=local_only)
        except Unusable as exc:
            return f"{item['pmcid']}: {exc}"

    with httpx.Client(timeout=60) as http, ThreadPoolExecutor(8) as pool:
        results = list(pool.map(one, wanted))
    kept = [r for r in results if not isinstance(r, str)]
    left_out = [r for r in results if isinstance(r, str)]
    if not check:
        body = "\n\n".join(f"# {title}\n\n{text}" for title, text, _ in kept) + "\n"
        (corpus_dir / "source.md").write_text(body, encoding="utf-8")
        chapters = {title: info for title, _, info in kept}
        (corpus_dir / "chapters.json").write_text(
            json.dumps(chapters, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    return len(kept), left_out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("corpus")
    parser.add_argument("--check", action="store_true", help="report only, write nothing")
    args = parser.parse_args()
    count, problems = build(get_settings().data_dir / "raw" / args.corpus, check=args.check)
    print(f"{count} articles usable")
    print("\n".join(f"left out {p}" for p in problems))
    sys.exit(0 if count else 1)
