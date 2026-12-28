"""Build a corpus from the Charak Samhita New Edition (carakasamhitaonline.com, CC BY-NC-SA 4.0).

    python -m app.ingestion.charaka [--from DIR]

data/raw/charaka_csne/selection.json names the chapters. Each page is downloaded (or read from DIR/<page>.html), its
licence is checked, and the English translation and the section on principles are kept. The Sanskrit, the
transliteration and the applied commentary are left out, and so are sentences that give amounts of medicines.
A chapter with "until" is kept only up to that heading: the chapters on treatment open with the causes, signs and
course of a disease, and only that part is wanted.
"""

import argparse
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path

import httpx

from app.config import get_settings

from .sushruta import sentences_without_recipes

CORPUS = "charaka_csne"
SITE = "https://www.carakasamhitaonline.com/index.php?title="
LICENSE = "CC BY-NC-SA 4.0"
_HEADINGS = {"h2", "h3", "h4", "h5"}
_TEXT = {"p", "li", "dd"}
_VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "source", "col"}
# Kept from the page: these two parts and any part about the subject itself, up to the applied commentary.
_FIRST_PART = re.compile(r"sanskrit text|english translation", re.I)
_LAST_PART = re.compile(r"vidhi vimarsh|applied inferen|related chapters|references|further reading|send us|navigation", re.I)


class _Page(HTMLParser):
    """Collects (kind, text) for headings and paragraphs outside the collapsed Sanskrit blocks."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str]] = []
        self._skip = 0  # depth inside an element whose text is not wanted
        self._parts: list[str] = []

    def _close(self, kind: str):
        text = re.sub(r"\s+", " ", "".join(self._parts)).strip()
        if text:
            self.blocks.append((kind, text))
        self._parts = []

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            self._parts.append(" ")
            return
        classes = dict(attrs).get("class") or ""
        if self._skip or tag in {"table", "style", "script"} or re.search(r"mw-collapsible|toc\b|reference|editsection", classes):
            self._skip += 1
        elif tag in _HEADINGS | _TEXT:
            self._close("text")

    def handle_endtag(self, tag):
        if tag in _VOID:
            return
        if self._skip:
            self._skip -= 1
        elif tag in _HEADINGS:
            self._close("heading")
        elif tag in _TEXT:
            self._close("item" if tag == "li" else "text")

    def handle_data(self, data):
        if not self._skip:
            self._parts.append(data)


def chapter_text(page: str, until: str | None = None) -> str:
    """The translation and the principles of one chapter page, with verse numbers written out."""
    if "creativecommons.org/licenses/by-nc-sa/4.0" not in page:
        raise ValueError("the page does not state the expected licence")
    parser = _Page()
    parser.feed(page)
    parser.close()
    out: list[str] = []
    inside = stopped = False
    for kind, text in parser.blocks:
        if kind == "heading":
            if inside and until and text.startswith(until):
                stopped = True
                break
            if _FIRST_PART.search(text):
                inside = True
                continue
            if inside and _LAST_PART.search(text):
                break
            if inside:
                if out and out[-1].startswith("## "):
                    out.pop()  # a heading without text of its own
                out.append(f"## {text}")
        elif inside and not re.search(r"[\u0900-\u097f]|\|\|", text):
            text = sentences_without_recipes(text)
            text = re.sub(r"\s*\[(\d+(?:\s?[-\u2013,]\s?\d+)*)\]", r" (verse \1)", text)
            if text:
                out.append(f"- {text}" if kind == "item" else text)
    if until and not stopped:
        raise ValueError(f"no heading starts with {until!r}")  # the treatments would slip in
    if out and out[-1].startswith("## "):
        out.pop()
    if len(" ".join(out).split()) < 300:
        raise ValueError("no translation found on the page")
    return "\n\n".join(out)


def build(corpus_dir: Path, folder: Path | None = None) -> list[tuple[str, int]]:
    """Writes the corpus and returns (chapter, words) for each. Writes nothing if a chapter fails."""
    out, chapters, sizes = [], {}, []
    for c in json.loads((corpus_dir / "selection.json").read_text(encoding="utf-8"))["chapters"]:
        if folder:
            page = (folder / f"{c['page']}.html").read_text(encoding="utf-8")
        else:
            reply = httpx.get(SITE + c["page"], timeout=60)
            reply.raise_for_status()
            page = reply.text
            time.sleep(1)  # one small academic site
        try:
            text = chapter_text(page, c.get("until"))
        except ValueError as exc:
            raise ValueError(f"{c['page']}: {exc}") from exc
        title = f"{c['section']} {c['number']}: {c['title']}"
        out.append(f"# {title}\n\n{text}\n")
        sizes.append((title, len(text.split())))
        chapters[title] = {
            "url": SITE + c["page"],
            "license": LICENSE,
            "citation": f"Charak Samhita New Edition, {c['section']} ch. {c['number']} ({c['page'].replace('_', ' ')})",
        }
    (corpus_dir / "source.md").write_text("\n".join(out), encoding="utf-8")
    (corpus_dir / "chapters.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="folder", type=Path, help="folder with <page>.html files already downloaded")
    args = parser.parse_args()
    sizes = build(get_settings().data_dir / "raw" / CORPUS, args.folder)
    for title, words in sizes:
        print(f"{words:6} words  {title}")
    print(f"{len(sizes)} chapters, {sum(w for _, w in sizes)} words")


if __name__ == "__main__":
    main()
