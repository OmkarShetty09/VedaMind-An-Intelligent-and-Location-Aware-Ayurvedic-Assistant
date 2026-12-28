import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class WeatherSnapshot(models.Model):
    """Cached weather per location. 'source' records provenance honestly."""

    lat = models.FloatField(db_index=True)
    lon = models.FloatField()
    fetched_at = models.DateTimeField(db_index=True)
    payload = models.JSONField(default=dict)
    source = models.CharField(max_length=16, default="open-meteo")  # open-meteo | stale

    class Meta:
        indexes = [models.Index(fields=["lat", "lon", "fetched_at"])]

    def __str__(self):
        return f"{self.lat:.2f},{self.lon:.2f} @ {self.fetched_at:%Y-%m-%d %H:%M} ({self.source})"

    @property
    def temperature_c(self):
        return (self.payload.get("current") or {}).get("temp")

    @property
    def is_stale(self) -> bool:
        return self.age > timedelta(minutes=settings.WEATHER_CACHE_TTL_MINUTES)

    @property
    def is_expired(self) -> bool:
        """Too old to show at all, even when the provider is down."""
        return self.age > timedelta(minutes=settings.WEATHER_MAX_STALE_MINUTES)

    @property
    def age(self) -> timedelta:
        return timezone.now() - self.fetched_at


class GeoLocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="geo_location")
    lat = models.FloatField()
    lon = models.FloatField()
    accuracy = models.FloatField(default=0.0)  # meters; 0 = unknown
    source = models.CharField(max_length=16, default="gps")  # gps | ip | user | default
    confidence = models.FloatField(default=1.0)
    place_name = models.CharField(max_length=255, blank=True, default="")
    timezone = models.CharField(max_length=64, blank=True, default="")  # zone of the place; "" = not known yet
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user_id}: {self.lat},{self.lon} ({self.source})"
