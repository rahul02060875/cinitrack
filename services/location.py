"""Theatre discovery by city, locality and distance."""
import math

import config
from services import catalogue


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance between two points on Earth, in kilometres."""
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def valid_point(value):
    """(lat, lon) floats if the browser sent a sensible location, else None."""
    try:
        lat, lon = float(value["lat"]), float(value["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def nearest_city(point):
    return min(config.CITIES, key=lambda c: haversine_km(*point, *config.CITIES[c]))


def find_theatres(city, origin=None, search="", amenities=(), max_price=None, language=None,
                  sort="distance"):
    """Theatres in a city with their upcoming shows, filtered and sorted.

    Distance is measured from the shared location, or the city centre."""
    origin = origin or config.CITIES[city]
    words = search.lower().split()
    results = []
    for theatre in catalogue.theatres_with_shows(city):
        text = f"{theatre['name']} {theatre['locality']} {theatre['address']}".lower()
        if not all(w in text for w in words):
            continue
        if not set(amenities) <= set(theatre["amenities"]):
            continue
        if max_price and (theatre["min_price"] is None or theatre["min_price"] > max_price):
            continue
        if language and language not in theatre["languages"]:
            continue
        theatre["distance_km"] = round(
            haversine_km(*origin, theatre["latitude"], theatre["longitude"]), 1)
        results.append(theatre)
    if sort == "price":
        results.sort(key=lambda t: (t["min_price"] is None, t["min_price"], t["distance_km"]))
    elif sort == "name":
        results.sort(key=lambda t: t["name"])
    else:
        results.sort(key=lambda t: t["distance_km"])
    return results
