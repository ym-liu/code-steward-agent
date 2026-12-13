"""The cities we know, with their latitude and longitude."""

CITIES = {
    "montreal": (45.50, -73.57),
    "toronto": (43.65, -79.38),
    "vancouver": (49.28, -123.12),
}


def find_city(name):
    return CITIES[name.lower()]
