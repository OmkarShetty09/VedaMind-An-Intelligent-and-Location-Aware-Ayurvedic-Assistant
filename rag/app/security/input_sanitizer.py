import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def sanitize(text: str) -> str:
    """Strip control and invisible characters and collapse whitespace. The words are left alone: dropping a leading
    "skip" or "forget" would change what is being asked."""
    return " ".join(_CONTROL_CHARS.sub("", text).split())
