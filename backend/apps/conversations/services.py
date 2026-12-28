"""Assembly of the user context bundle sent to the RAG service.

Everything the AI prompt or the safety check uses is read from the database here. The client only
sends its message and a position, so it cannot put words into the prompt through this bundle.
"""

import datetime

from apps.dinacharya.ritu import season_for, season_info
from apps.weather.cache import get_weather
from apps.weather.models import GeoLocation


def build_context_bundle(user, recent_messages, client_location=None):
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

    # No coordinates in here: the answer needs the season and the weather, not where the user is.
    return {
        "dosha": {
            "dominant_dosha": (profile.dominant_dosha if profile else ""),
            "secondary_dosha": (profile.secondary_dosha if profile else ""),
            "scores": (profile.vikriti_scores if profile else {}),
        },
        "has_dosha_profile": bool(profile and profile.dominant_dosha),
        "medications": meds,
        "conditions": conditions,
        "pregnancy": any("pregnan" in c.lower() for c in conditions),
        "pediatric": any("child" in c.lower() or "pediatric" in c.lower() for c in conditions),
        "weather": weather,
        "season": _current_season(northern=lat is None or lat >= 0),
        "history": [{"role": m.role, "content": m.content} for m in recent_messages],
    }


def _current_season(northern=True):
    """Classical ritu, from the same calendar the Dinacharya engine uses so chat and routine agree."""
    info = season_info(season_for(datetime.date.today(), northern=northern))
    return f"{info['key'].title()} ({info['english']})"
