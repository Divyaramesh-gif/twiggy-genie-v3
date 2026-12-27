"""A food idea that suits the weather in the user's city, from Open-Meteo (free, no key). Silent when it can't be reached."""
import logging
import os
import threading
import time

import httpx

log = logging.getLogger("twiggy.weather")
_cache: dict[str, tuple[float, dict | None]] = {}
_lock = threading.Lock()
WET = {*range(51, 68), *range(80, 83), *range(95, 100)}  # WMO codes for drizzle, rain, showers and storms


def idea(temp: float, wet: bool, city: str) -> dict | None:
    if wet:
        return {"note": f"It's raining in {city}, {temp:.0f}°C", "idea": "Something hot and spicy for this rain"}
    if temp >= 32:
        return {"note": f"It's {temp:.0f}°C in {city}", "idea": "Something light and not spicy for this heat"}
    if temp <= 18:
        return {"note": f"It's {temp:.0f}°C in {city}", "idea": "A hot, filling dinner for this cold"}
    return None


def suggestion(city: str, lat: float, lng: float) -> dict | None:
    if os.getenv("WEATHER") == "off":
        return None
    with _lock:
        hit = _cache.get(city)
        if hit and time.monotonic() - hit[0] < 1800:
            return hit[1]
        out = None
        try:
            r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=2.5, params={
                "latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation,weather_code"})
            r.raise_for_status()
            now = r.json()["current"]
            out = idea(float(now["temperature_2m"]), now.get("weather_code") in WET or (now.get("precipitation") or 0) > 0.1, city)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.info("no weather for %s: %s", city, type(e).__name__)
        _cache[city] = (time.monotonic(), out)
        return out
