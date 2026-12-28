"""Cache-first weather access with graceful degradation. Never fabricates data."""

import logging

from django.utils import timezone

from apps.core.metrics import WEATHER

from .clients import WeatherClientError, fetch_one_call
from .models import WeatherSnapshot

logger = logging.getLogger(__name__)

# ~1 km. Neighbours share a reading, and no exact position is stored.
_DECIMALS = 2


def get_weather(lat: float, lon: float) -> dict:
    """Return {payload, source, fetched_at}.

    source: "open-meteo" (current), "stale" (provider down, reading less than WEATHER_MAX_STALE_MINUTES
    old) or "unavailable" (empty payload).
    """
    lat, lon = round(lat, _DECIMALS), round(lon, _DECIMALS)
    snapshot = WeatherSnapshot.objects.filter(lat=lat, lon=lon).order_by("-fetched_at").first()
    if snapshot and not snapshot.is_stale:
        return _result(snapshot, "open-meteo", "cached")

    try:
        data = fetch_one_call(lat, lon)
    except WeatherClientError as exc:
        logger.warning("Weather unavailable: %s", exc)
        if snapshot and not snapshot.is_expired:
            return _result(snapshot, "stale", "stale")
        WEATHER.labels("unavailable").inc()
        return {"payload": {}, "source": "unavailable", "fetched_at": None}

    if snapshot:
        snapshot.payload, snapshot.fetched_at = data, timezone.now()
        snapshot.save(update_fields=["payload", "fetched_at"])
    else:
        snapshot = WeatherSnapshot.objects.create(
            lat=lat, lon=lon, payload=data, source="open-meteo", fetched_at=timezone.now()
        )
    return _result(snapshot, "open-meteo", "fetched")


def _result(snapshot: WeatherSnapshot, source: str, metric: str) -> dict:
    WEATHER.labels(metric).inc()
    return {"payload": snapshot.payload, "source": source, "fetched_at": snapshot.fetched_at}
