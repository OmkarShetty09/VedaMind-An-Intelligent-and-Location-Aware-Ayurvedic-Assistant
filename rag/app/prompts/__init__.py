from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.security.prompt_injection import as_data, wrap_user_content

_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def load_template(name: str):
    return _ENV.get_template(name)


def render_system_grounded(
    passages: list[dict],
    user_message: str,
    dosha: dict | None = None,
    season: str | None = None,
    medications: list[str] | None = None,
    conditions: list[str] | None = None,
    weather: str | None = None,
    history: list[dict] | None = None,
    mentioned_medications: list[str] | None = None,
    avoid_herbs: list[dict] | None = None,
) -> list[dict]:
    """history: earlier turns of this conversation (oldest first, current message excluded)."""
    primary = (dosha or {}).get("dominant_dosha", "")
    system = load_template("system_grounded.j2").render(
        passages=passages,
        dosha={"primary": primary, "secondary": dosha.get("secondary_dosha", "")} if primary else None,
        season=season,
        weather=weather,
        medications=[as_data(m) for m in dict.fromkeys([*(medications or []), *(mentioned_medications or [])])],
        avoid_herbs=avoid_herbs or [],
        conditions=[as_data(c) for c in conditions or []],
    )
    earlier = []
    for turn in (history or [])[-6:]:
        content = (turn.get("content") or "").strip()
        if not content or turn.get("role") not in ("user", "assistant"):
            continue
        content = wrap_user_content(content[:1000]) if turn["role"] == "user" else content[:1500]
        earlier.append({"role": turn["role"], "content": content})
    return [
        {"role": "system", "content": system},
        *earlier,
        {"role": "user", "content": wrap_user_content(user_message)},
    ]


def refusal_text() -> str:
    return load_template("refusal.j2").render().strip()
