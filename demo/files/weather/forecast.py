"""Prints today's temperature for a city, from the free Open-Meteo API."""

import json
import sys
import urllib.request

from cities import find_city

URL = "https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}&current=temperature_2m"


def get_temperature(city):
    latitude, longitude = find_city(city)
    with urllib.request.urlopen(URL.format(latitude, longitude), timeout=10) as response:
        return json.load(response)["current"]["temperature_2m"]


if __name__ == "__main__":
    print(f"{sys.argv[1]}: {get_temperature(sys.argv[1])} °C")
