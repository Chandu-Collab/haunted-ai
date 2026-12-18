"""Real weather from OpenWeather (when a key is set), turned into a "spiritual atmosphere".

Without a key, simulated weather is returned so the feature still works in development.
"""

import logging
import random
import time
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_CACHE_SECONDS = 10 * 60
_DEFAULT_COORDS = (40.7128, -74.0060)
_MOON_PHASES = [
    "New Moon",
    "Waxing Crescent",
    "First Quarter",
    "Waxing Gibbous",
    "Full Moon",
    "Waning Gibbous",
    "Last Quarter",
    "Waning Crescent",
]


def moon_phase(now: datetime) -> str:
    known_new_moon = datetime(2000, 1, 6, tzinfo=UTC)
    days = (now - known_new_moon).total_seconds() / 86400
    return _MOON_PHASES[int((days % 29.53) / 29.53 * 8) % 8]


def spiritual_factors(f: dict[str, Any]) -> dict[str, int]:
    intensity, activity, veil = 30.0, 25.0, 20.0
    condition = f["condition"]
    bumps = {
        "Thunderstorm": (40, 35, 45),
        "Fog": (25, 30, 35),
        "Mist": (25, 30, 35),
        "Rain": (15, 10, 20),
        "Snow": (20, 15, 25),
    }
    if condition in bumps:
        a, b, c = bumps[condition]
        intensity, activity, veil = intensity + a, activity + b, veil + c
    if f["isNight"]:
        intensity, activity, veil = intensity + 25, activity + 30, veil + 20
    if f["moonPhase"] == "Full Moon":
        intensity, activity, veil = intensity + 30, activity + 35, veil + 25
    elif f["moonPhase"] == "New Moon":
        intensity, activity, veil = intensity + 20, activity + 15, veil + 40
    if f["pressure"] < 1000:
        factor = (1000 - f["pressure"]) / 20
        intensity, activity, veil = intensity + factor, activity + factor, veil + factor * 1.5
    if f["humidity"] > 80:
        intensity, activity = intensity + 10, activity + 15
    if f["windSpeed"] > 15:
        intensity, activity = intensity + 8, activity + 12
    if f["visibility"] < 5000:
        factor = (5000 - f["visibility"]) / 500
        intensity, activity, veil = intensity + factor, activity + factor * 1.2, veil + factor * 0.8
    if f["temperature"] < 5 or f["temperature"] > 30:
        intensity, activity = intensity + 10, activity + 8
    return {
        "spiritualIntensity": min(100, round(intensity)),
        "paranormalActivity": min(100, round(activity)),
        "veilThinness": min(100, round(veil)),
    }


def weather_mood(
    condition: str, temperature: float, cloud_cover: float, is_night: bool, s: dict[str, int]
) -> str:
    if condition == "Thunderstorm" or s["veilThinness"] > 80:
        return "ominous"
    if condition in ("Fog", "Mist") and is_night:
        return "mystical"
    if s["paranormalActivity"] > 75:
        return "eerie"
    if condition in ("Rain", "Snow") or cloud_cover > 70:
        return "mysterious" if s["spiritualIntensity"] > 60 else "gloomy"
    if condition == "Clear" and temperature > 25 and not is_night:
        return "energetic"
    if condition == "Clear" and is_night:
        return "mystical" if s["veilThinness"] > 50 else "calm"
    return "mysterious" if s["spiritualIntensity"] > 40 else "cheerful"


def _assemble(base: dict[str, Any], location: dict[str, Any]) -> dict[str, Any]:
    phase = moon_phase(datetime.now(UTC))
    factors = spiritual_factors({**base, "moonPhase": phase})
    return {
        "condition": base["condition"],
        "temperature": base["temperature"],
        "description": base["description"],
        "humidity": base["humidity"],
        "windSpeed": base["windSpeed"],
        "cloudCover": base["cloudCover"],
        "isNight": base["isNight"],
        "moonPhase": phase,
        "barometricPressure": base["pressure"],
        "visibility": base["visibility"],
        "mood": weather_mood(
            base["condition"], base["temperature"], base["cloudCover"], base["isNight"], factors
        ),
        **factors,
        "location": location,
    }


class WeatherService:
    def __init__(self, api_key: str, http: httpx.AsyncClient | None = None) -> None:
        self._api_key = api_key
        self._http = http
        self._cache: dict[tuple[float, float], tuple[float, dict[str, Any]]] = {}

    async def current(self, lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
        coords = (lat, lon) if lat is not None and lon is not None else _DEFAULT_COORDS
        key = (round(coords[0], 2), round(coords[1], 2))
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < _CACHE_SECONDS:
            return cached[1]

        weather = None
        if self._api_key:
            weather = await self._fetch(*coords)
        if weather is None:
            weather = self._simulated(*coords)
        self._cache[key] = (time.monotonic(), weather)
        return weather

    async def _fetch(self, lat: float, lon: float) -> dict[str, Any] | None:
        params = {"lat": lat, "lon": lon, "appid": self._api_key}
        http = self._http or httpx.AsyncClient(timeout=8)
        try:
            weather_res = await http.get(
                "https://api.openweathermap.org/data/2.5/weather",
                params={**params, "units": "metric"},
            )
            weather_res.raise_for_status()
            data = weather_res.json()
            place: dict[str, Any] = {}
            geo_res = await http.get(
                "https://api.openweathermap.org/geo/1.0/reverse", params={**params, "limit": 1}
            )
            if geo_res.is_success and geo_res.json():
                place = geo_res.json()[0]
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            logger.warning("Weather lookup failed, using simulated weather: %s", exc)
            return None
        finally:
            if self._http is None:
                await http.aclose()

        now = time.time()
        sys_info = data.get("sys", {})
        main = data.get("main", {})
        base = {
            "condition": (data.get("weather") or [{}])[0].get("main", "Clear"),
            "description": (data.get("weather") or [{}])[0].get("description", "clear sky"),
            "temperature": round(float(main.get("temp", 20)), 1),
            "humidity": main.get("humidity", 50),
            "pressure": main.get("pressure", 1013),
            "windSpeed": data.get("wind", {}).get("speed", 0),
            "cloudCover": data.get("clouds", {}).get("all", 0),
            "visibility": data.get("visibility", 10000),
            "isNight": not (sys_info.get("sunrise", 0) <= now <= sys_info.get("sunset", 0)),
        }
        location = {
            "city": place.get("name") or data.get("name") or "Unknown",
            "country": place.get("country") or sys_info.get("country") or "Unknown",
            "state": place.get("state", ""),
            "timezone": "UTC",
            "coordinates": {"lat": lat, "lon": lon},
        }
        return _assemble(base, location)

    @staticmethod
    def _simulated(lat: float, lon: float) -> dict[str, Any]:
        condition = random.choice(
            ["Clear", "Clouds", "Rain", "Thunderstorm", "Snow", "Mist", "Fog"]
        )
        hour = datetime.now().hour
        base = {
            "condition": condition,
            "description": {
                "Clear": "clear sky",
                "Clouds": "few clouds",
                "Rain": "light rain",
                "Thunderstorm": "thunderstorm",
                "Snow": "light snow",
                "Mist": "misty",
                "Fog": "foggy",
            }[condition],
            "temperature": float(random.randint(15, 35)),
            "humidity": random.randint(30, 100),
            "pressure": random.randint(990, 1030),
            "windSpeed": random.randint(0, 20),
            "cloudCover": random.randint(0, 100),
            "visibility": random.randint(1000, 10000),
            "isNight": hour < 6 or hour > 20,
        }
        location = {
            "city": "Mystery Location",
            "country": "Ethereal Realm",
            "timezone": "UTC",
            "coordinates": {"lat": lat, "lon": lon},
        }
        return _assemble(base, location)


def weather_prompt(weather: dict[str, Any] | None) -> str:
    if not weather:
        return ""
    location = weather.get("location") or {}
    lines = [
        f"Location: {location.get('city')}, {location.get('country')}",
        f"Weather: {weather['condition']} ({weather['description']}), {weather['temperature']}°C",
        f"Time: {'night' if weather['isNight'] else 'day'}; moon: {weather['moonPhase']}",
        f"Spiritual intensity {weather['spiritualIntensity']}/100, paranormal activity "
        f"{weather['paranormalActivity']}/100, veil thinness {weather['veilThinness']}/100",
        f"Overall mood: {weather['mood']}",
    ]
    return "\n".join(lines)
