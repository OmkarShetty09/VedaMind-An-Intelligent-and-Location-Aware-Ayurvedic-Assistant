"""Assembly of the user context bundle sent to the RAG service.

Everything the AI prompt or the safety check uses is read from the database here. The client only
sends its message and a position, so it cannot put words into the prompt through this bundle.
"""

import datetime
import logging

from apps.dinacharya.ritu import season_for, season_info
from apps.guardrails.chat_disclosures import (
    child_in_chat,
    kidney_disease_in_chat,
    medications_in_chat,
    pregnancy_in_chat,
)
from apps.guardrails.views_utils import context_flags
from apps.weather.cache import get_weather
from apps.weather.models import GeoLocation

logger = logging.getLogger(__name__)


def build_context_bundle(user, recent_messages, client_location=None, user_turns=None):
    profile = getattr(user, "dosha_profile", None)
    meds = list(user.medications.filter(active=True).values_list("free_text", flat=True))
    conditions = list(user.conditions.filter(active=True).values_list("condition", flat=True))
    geo = GeoLocation.objects.filter(user=user).first()

    weather = {}
    lat = (client_location or {}).get("lat")
    if geo is not None:
        lat = geo.lat
        result = get_weather(geo.lat, geo.lon)
        # Only a current reading may be stated as today's weather.
        if result["source"] == "open-meteo":
            current = result["payload"].get("current") or {}
            weather = {
                "temp_c": current.get("temp"),
                "humidity": current.get("humidity"),
                "condition": ((current.get("weather") or [{}])[0]).get("description", ""),
            }

    history = [{"role": m.role, "content": m.content} for m in recent_messages]
    # Every user turn counts, not just the recent ones: a medicine named ten questions ago still matters.
    user_turns = [m["content"] or "" for m in history if m["role"] == "user"] if user_turns is None else user_turns
    mentioned_meds = medications_in_chat(user_turns)
    flags = context_flags({"conditions": conditions})
    pregnant = flags["pregnancy"] or pregnancy_in_chat(user_turns)
    child = flags["pediatric"] or child_in_chat(user_turns)
    kidney = flags["renal"] or kidney_disease_in_chat(user_turns)
    in_chat = [name for name, on in (("pregnancy", pregnant), ("child", child), ("kidney disease", kidney)) if on]
    all_meds = list(dict.fromkeys([*meds, *mentioned_meds]))

    # No coordinates in here: the answer needs the season and the weather, not where the user is.
    return {
        "dosha": {
            "dominant_dosha": (profile.dominant_dosha if profile else ""),
            "secondary_dosha": (profile.secondary_dosha if profile else ""),
            "scores": (profile.vikriti_scores if profile else {}),
        },
        "has_dosha_profile": bool(profile and profile.dominant_dosha),
        "medications": meds,
        # Medicines named in this conversation but not saved on the profile. The guardrail treats
        # them as declared, so "I take warfarin" still counts two questions later.
        "mentioned_medications": mentioned_meds,
        "avoid_herbs": _herbs_to_avoid(all_meds, [*conditions, *in_chat]),
        "conditions": conditions,
        "pregnancy": pregnant,
        "pediatric": child,
        "renal": kidney,
        "weather": weather,
        "season": _current_season(northern=lat is None or lat >= 0),
        "history": history,
    }


def _herbs_to_avoid(medications: list[str], conditions: list[str]) -> list[dict]:
    """Herbs that a block-level rule forbids for this user, so the model is told not to suggest them.

    The rules engine checks what the user asked about; this is the other direction, and stops the
    assistant recommending a herb that interacts with their own medicine.
    """
    if not medications and not conditions:
        return []
    try:
        from apps.guardrails.cautions import herbs_to_avoid

        return herbs_to_avoid(medications, conditions)
    except Exception:
        logger.exception("Could not build the do-not-recommend herb list")
        return []


def _current_season(northern=True):
    """Classical ritu, from the same calendar the Dinacharya engine uses so chat and routine agree."""
    info = season_info(season_for(datetime.date.today(), northern=northern))
    return f"{info['key'].title()} ({info['english']})"
