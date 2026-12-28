"""Routine generation from what is saved for the user: place, weather and dosha."""

from datetime import date, datetime
from zoneinfo import ZoneInfo, available_timezones

from apps.weather.cache import get_weather
from apps.weather.models import GeoLocation

from .engine import ENGINE_VERSION, build_routine, dosha_personalization, persist_routine, place_key
from .models import DinacharyaRecommendation


def _saved_place(user) -> GeoLocation | None:
    return GeoLocation.objects.filter(user=user).first()


def _zone(user, geo: GeoLocation | None) -> ZoneInfo:
    """The zone of the saved place; someone who picked another city wants that city's clock."""
    return ZoneInfo((geo.timezone if geo else "") or user.timezone)


def local_date(user) -> date:
    """Today where the routine applies, not on the server."""
    return datetime.now(_zone(user, _saved_place(user))).date()


def generate_routine(user) -> DinacharyaRecommendation:
    """Build today's routine and save it."""
    geo = _saved_place(user)
    lat = lon = None
    weather = {"payload": {}, "source": "no_location"}
    if geo is not None:
        lat, lon = geo.lat, geo.lon
        weather = get_weather(lat, lon)
        zone = weather["payload"].get("timezone", "")
        if not geo.timezone and zone in available_timezones():
            geo.timezone = zone
            geo.save(update_fields=["timezone"])

    routine = build_routine(
        user,
        weather_payload=weather["payload"],
        weather_source=weather["source"],
        lat=lat,
        lon=lon,
        northern=lat is None or lat >= 0,
        tz=_zone(user, geo),
    )
    return persist_routine(user, routine)


def is_stale(rec: DinacharyaRecommendation, user) -> bool:
    """The saved routine was built for another dosha result or place, or by an older engine."""
    snapshot = rec.inputs_snapshot or {}
    built_for = snapshot.get("personalization") or {}
    now = dosha_personalization(user)
    geo = _saved_place(user)
    place = place_key(geo.lat, geo.lon) if geo else ""
    return (
        rec.engine_version != ENGINE_VERSION
        or (built_for.get("dominant"), built_for.get("secondary")) != (now["dominant"], now["secondary"])
        or (snapshot.get("conditions") or {}).get("place", "") != place
    )
