import httpx
from django.conf import settings

_WMO_DESCRIPTIONS = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing rime fog",
    51: "light drizzle",
    56: "light freezing drizzle",
    57: "dense freezing drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "slight snow",
    73: "moderate snow",
    75: "heavy snow",
    77: "snow grains",
    80: "slight rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    85: "slight snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with slight hail",
    99: "thunderstorm with heavy hail",
}


class WeatherClientError(Exception):
    pass


def fetch_one_call(lat: float, lon: float) -> dict:
    """Fetch current weather from Open-Meteo. Raises WeatherClientError on any fault."""
    try:
        resp = httpx.get(
            settings.OPEN_METEO_FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,"
                    "pressure_msl,cloud_cover,precipitation,uv_index,visibility,"
                    "dew_point_2m"
                ),
                "timezone": "auto",
            },
            timeout=settings.EXTERNAL_HTTP_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise WeatherClientError(f"transport error: {exc}") from exc
    if resp.status_code == 429:
        raise WeatherClientError("rate limited (429)")
    if resp.status_code != 200:
        raise WeatherClientError(f"http {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise WeatherClientError("malformed payload") from exc
    if "current" not in data:
        raise WeatherClientError("missing current block")
    return _normalize(data)


def _normalize(data: dict) -> dict:
    """Convert Open-Meteo response to the shape downstream code expects.

    Open-Meteo:  current.temperature_2m, current.relative_humidity_2m, current.weather_code
    Expected:   current.temp, current.humidity, current.weather[0].description
    """
    raw = data["current"]
    # A missing or unknown code stays blank: 0 would claim a clear sky nobody measured.
    description = _WMO_DESCRIPTIONS.get(raw.get("weather_code"), "")

    return {
        "timezone": data.get("timezone") or "",
        "current": {
            "temp": raw.get("temperature_2m"),
            "humidity": raw.get("relative_humidity_2m"),
            "feels_like": raw.get("apparent_temperature"),
            "wind_speed": raw.get("wind_speed_10m"),
            "wind_direction": raw.get("wind_direction_10m"),
            "wind_gusts": raw.get("wind_gusts_10m"),
            "pressure": raw.get("pressure_msl"),
            "cloud_cover": raw.get("cloud_cover"),
            "precipitation": raw.get("precipitation"),
            "uv_index": raw.get("uv_index"),
            "visibility": raw.get("visibility"),
            "dew_point": raw.get("dew_point_2m"),
            "weather": [{"description": description}],
        },
    }


def reverse_geocode(lat: float, lon: float) -> str:
    """Return 'City, State' from coordinates via Nominatim. Empty string on failure."""
    try:
        resp = httpx.get(
            settings.NOMINATIM_REVERSE_URL,
            params={"lat": lat, "lon": lon, "format": "json", "zoom": 10},
            headers={"User-Agent": settings.GEOCODER_USER_AGENT},
            timeout=settings.EXTERNAL_HTTP_TIMEOUT_SECONDS,
        )
        addr = resp.json().get("address", {})
        city = addr.get("city") or addr.get("town") or addr.get("village") or ""
        state = addr.get("state", "")
        if city and state and city != state:
            return f"{city}, {state}"
        return city or state
    except Exception:
        return ""


def search_places(query: str, limit: int = 5) -> list[dict]:
    """Forward geocoding (city name -> coordinates) via Open-Meteo. Raises WeatherClientError on faults.

    Used when the browser's location permission is blocked: the user types their city instead.
    """
    try:
        resp = httpx.get(
            settings.OPEN_METEO_GEOCODING_URL,
            params={"name": query, "count": limit, "language": "en", "format": "json"},
            timeout=settings.EXTERNAL_HTTP_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise WeatherClientError(f"transport error: {exc}") from exc
    if resp.status_code != 200:
        raise WeatherClientError(f"http {resp.status_code}")
    places = []
    for item in resp.json().get("results") or []:
        region = ", ".join(part for part in (item.get("admin1"), item.get("country")) if part)
        places.append(
            {
                "name": item.get("name", ""),
                "region": region,
                "label": ", ".join(part for part in (item.get("name"), item.get("admin1")) if part),
                "lat": item["latitude"],
                "lon": item["longitude"],
                "timezone": item.get("timezone") or "",
            }
        )
    return places
