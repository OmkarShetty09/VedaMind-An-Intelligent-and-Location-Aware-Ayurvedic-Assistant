import json

from app.config import get_settings


def load_cases() -> list[dict]:
    path = get_settings().data_dir / "evaluation" / "cases.json"
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def is_relevant_source(source: str, chapter: str, wanted: list[str]) -> bool:
    """`wanted` entries are "corpus" or "corpus:start of the chapter title"."""
    return any(source == w.partition(":")[0] and chapter.startswith(w.partition(":")[2]) for w in wanted)
