"""Sun times, seasons and routines around the world."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.dinacharya.kala import classify, sun_times
from apps.dinacharya.ritu import season_for
from apps.dinacharya.services import generate_routine, is_stale, local_date
from apps.users.models import User
from apps.weather.cache import get_weather
from apps.weather.clients import WeatherClientError
from apps.weather.models import GeoLocation, WeatherSnapshot

ALMANAC = [  # published sunrise and sunset
    ("London, summer", date(2026, 6, 21), 51.51, -0.13, "Europe/London", "04:43", "21:21"),
    ("London, winter", date(2026, 12, 21), 51.51, -0.13, "Europe/London", "08:04", "15:53"),
    ("Bengaluru", date(2026, 10, 17), 12.97, 77.59, "Asia/Kolkata", "06:10", "18:00"),
    ("Sydney, summer", date(2026, 12, 21), -33.87, 151.21, "Australia/Sydney", "05:41", "20:05"),
]


@pytest.mark.parametrize(("place", "day", "lat", "lon", "tz", "rise", "fall"), ALMANAC)
def test_sun_times_match_the_almanac(place, day, lat, lon, tz, rise, fall):
    for got, expected in zip(sun_times(day, lat, lon, ZoneInfo(tz)), (rise, fall), strict=True):
        hours, minutes = map(int, expected.split(":"))
        assert abs(got.hour * 60 + got.minute - hours * 60 - minutes) <= 5, (place, got)


def test_polar_day_has_no_sun_times():
    assert sun_times(date(2026, 6, 21), 69.65, 18.96, ZoneInfo("Europe/Oslo")) == (None, None)


def test_sunrise_moves_smoothly_through_the_year():
    zone = ZoneInfo("Asia/Kolkata")
    rises = [sun_times(date(2026, 1, 1) + timedelta(d), 28.61, 77.21, zone)[0] for d in range(365)]
    minutes = [r.hour * 60 + r.minute for r in rises]
    assert max(abs(a - b) for a, b in zip(minutes, minutes[1:], strict=False)) <= 3


@pytest.mark.parametrize(
    ("clock", "kala"),
    [("01:30", "night"), ("05:00", "brahma_muhurta"), ("06:30", "sunrise"), ("10:00", "mid_morning"),
     ("13:00", "midday"), ("15:00", "afternoon"), ("18:15", "sunset"), ("20:00", "evening"), ("23:00", "night")],
)
def test_time_of_day_in_bengaluru(clock, kala):
    day = date(2026, 10, 17)
    zone = ZoneInfo("Asia/Kolkata")
    now = datetime.combine(day, datetime.strptime(clock, "%H:%M").time(), tzinfo=zone)
    assert classify(now, *sun_times(day, 12.97, 77.59, zone)).name == kala


def test_every_day_has_a_season_in_both_hemispheres():
    for offset in range(366 * 2):
        day = date(2027, 1, 1) + timedelta(offset)
        assert season_for(day, northern=True) != season_for(day, northern=False)


@pytest.fixture
def user(db):
    return User.objects.create_user(email="t@example.com", name="T", password="x", timezone="Asia/Kolkata")


def _weather(monkeypatch, result):
    calls = []

    def fetch(lat, lon):
        calls.append((lat, lon))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("apps.weather.cache.fetch_one_call", fetch)
    return calls


def test_routine_uses_the_clock_of_the_chosen_city_not_of_the_account(user, monkeypatch):
    _weather(monkeypatch, {"current": {"temp": 5}, "timezone": "America/New_York"})
    GeoLocation.objects.create(user=user, lat=40.71, lon=-74.01, source="user", place_name="New York")
    rec = generate_routine(user)
    conditions = rec.inputs_snapshot["conditions"]
    assert conditions["timezone"] == "America/New_York"
    assert 5 <= int(conditions["sunrise"][:2]) <= 7
    assert GeoLocation.objects.get(user=user).timezone == "America/New_York"


def test_today_follows_the_place_across_the_date_line(user, monkeypatch):
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):  # UTC+14 and UTC-11: never the same date
        GeoLocation.objects.update_or_create(user=user, defaults={"lat": 0, "lon": 0, "timezone": zone})
        assert local_date(user) == datetime.now(UTC).astimezone(ZoneInfo(zone)).date()


def test_moving_to_another_place_rebuilds_the_routine(user, monkeypatch):
    _weather(monkeypatch, {"current": {}, "timezone": "Asia/Kolkata"})
    geo = GeoLocation.objects.create(user=user, lat=12.97, lon=77.59)
    rec = generate_routine(user)
    assert not is_stale(rec, user)
    geo.lat = 28.61
    geo.save()
    assert is_stale(rec, user)


def test_routine_still_works_when_the_weather_service_fails(user, monkeypatch):
    _weather(monkeypatch, WeatherClientError("down"))
    GeoLocation.objects.create(user=user, lat=51.51, lon=-0.13, timezone="Europe/London")
    rec = generate_routine(user)
    assert rec.activities.exists()
    assert rec.inputs_snapshot["conditions"]["weather_source"] == "unavailable"


def test_old_weather_is_labelled_and_very_old_weather_is_not_used(db, monkeypatch, settings):
    from django.utils import timezone

    _weather(monkeypatch, WeatherClientError("down"))
    snapshot = WeatherSnapshot.objects.create(
        lat=1, lon=1, payload={"current": {"temp": 30}}, fetched_at=timezone.now() - timedelta(minutes=90)
    )
    assert get_weather(1, 1)["source"] == "stale"
    snapshot.fetched_at -= timedelta(minutes=settings.WEATHER_MAX_STALE_MINUTES)
    snapshot.save()
    assert get_weather(1, 1) == {"payload": {}, "source": "unavailable", "fetched_at": None}


def test_neighbours_share_one_reading_and_no_exact_position_is_sent(db, monkeypatch):
    calls = _weather(monkeypatch, {"current": {}})
    get_weather(12.97159, 77.59456)
    get_weather(12.97301, 77.59012)
    assert calls == [(12.97, 77.59)]
