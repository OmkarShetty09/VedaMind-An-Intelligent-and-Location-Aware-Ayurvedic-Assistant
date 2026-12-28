from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .cache import get_weather
from .models import GeoLocation, WeatherSnapshot


@shared_task
def refresh_weather_sweep(active_days=2):
    """Hourly beat task: refresh cached weather for the places of recently active users."""
    since = timezone.now() - timedelta(days=active_days)
    places = GeoLocation.objects.filter(user__is_active=True, user__conversations__updated_at__gte=since)
    refreshed = 0
    for lat, lon in places.values_list("lat", "lon").distinct():
        if get_weather(lat, lon)["source"] == "open-meteo":
            refreshed += 1
    return {"refreshed": refreshed}


@shared_task
def purge_old_snapshots(days=2):
    """Readings are only useful for hours; keeping them longer would build a record of where users are."""
    return WeatherSnapshot.objects.filter(fetched_at__lt=timezone.now() - timedelta(days=days)).delete()[0]
