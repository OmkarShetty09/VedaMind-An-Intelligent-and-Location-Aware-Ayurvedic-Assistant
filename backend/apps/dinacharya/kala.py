"""Sun times and sun-relative time-of-day classification (kala)."""

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo

_MINUTES = 24 * 60
# Centre of the sun 0.833 degrees below the horizon: its radius plus atmospheric refraction.
_ZENITH = math.radians(90.833)


@dataclass
class Kala:
    name: str
    local_time: str
    approximate: bool = False


def sun_times(day: date, lat: float, lon: float, tz: tzinfo) -> tuple[time | None, time | None]:
    """(sunrise, sunset) as local clock times, or (None, None) when the sun does not rise or set that day.

    NOAA's general solar position equations; within about two minutes below the polar circles.
    """
    gamma = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    equation_of_time = 229.18 * (
        0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma)
    )
    declination = (
        0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma)
    )
    lat_r = math.radians(max(-89.9, min(89.9, lat)))
    cos_hour_angle = math.cos(_ZENITH) / (math.cos(lat_r) * math.cos(declination)) - math.tan(lat_r) * math.tan(
        declination
    )
    if not -1 <= cos_hour_angle <= 1:
        return None, None
    half_day = 4 * math.degrees(math.acos(cos_hour_angle))
    noon = 720 - 4 * lon - equation_of_time  # minutes after 00:00 UTC of `day`
    midnight = datetime.combine(day, time(), tzinfo=UTC)

    def local(minutes: float) -> time:
        moment = (midnight + timedelta(minutes=round(minutes))).astimezone(tz)
        return moment.time().replace(tzinfo=None)

    return local(noon - half_day), local(noon + half_day)


def classify(local_dt: datetime, sunrise: time | None = None, sunset: time | None = None) -> Kala:
    t = local_dt.time()
    clock = t.strftime("%H:%M")
    if sunrise and sunset:
        # Measured from sunrise around the clock, so a sunset near or after midnight still works.
        since_sunrise = (_minutes(t) - _minutes(sunrise)) % _MINUTES
        day_length = (_minutes(sunset) - _minutes(sunrise)) % _MINUTES
        if since_sunrise >= _MINUTES - 96:  # brahma muhurta: the 96 minutes before sunrise
            return Kala("brahma_muhurta", clock)
        if since_sunrise < 60:
            return Kala("sunrise", clock)
        if day_length <= since_sunrise < day_length + 60:
            return Kala("sunset", clock)
        if 12 <= t.hour < 14:
            return Kala("midday", clock)
        if 14 <= t.hour < 17:
            return Kala("afternoon", clock)
        if since_sunrise < day_length and t.hour < 12:
            return Kala("mid_morning", clock)
        return Kala("evening" if 17 <= t.hour < 22 else "night", clock)

    # No sun data: conservative clock-based fallback, flagged approximate.
    windows = (
        (4, "night"), (6, "brahma_muhurta"), (9, "sunrise"), (12, "mid_morning"), (14, "midday"),
        (17, "afternoon"), (19, "sunset"), (22, "evening"),
    )
    name = next((name for end, name in windows if t.hour < end), "night")
    return Kala(name, clock, approximate=True)


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute
