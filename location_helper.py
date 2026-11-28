"""
location_helper.py — GPS Distance & Automatic Stop Detection
------------------------------------------------------------
Uses the Haversine formula to compute the real-world distance (in meters)
between the bus's live GPS coordinates and each bus stop.
When the bus enters or leaves a stop's radius, arrival/departure events
are triggered automatically.
"""

import math
import config


def distance_in_meters(lat1, lng1, lat2, lng2):
    """Calculate the distance in meters between two GPS points."""
    earth_radius = 6371000  # Earth's radius in meters

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius * c


def check_stop_events(bus_lat, bus_lng, stops):
    """
    Compare the bus's current GPS position against all stops on its route.

    Returns a list of automatic events:
      - {"type": "arrived",  "stop": stop_dict}
      - {"type": "departed", "stop": stop_dict}
    """
    events = []
    for stop in stops:
        dist = distance_in_meters(bus_lat, bus_lng, stop["lat"], stop["lng"])

        # Case 1: Bus just arrived at this stop
        if dist <= config.STOP_ARRIVAL_RADIUS_METERS and stop["status"] != "arrived":
            events.append({"type": "arrived", "stop": stop, "distance_m": round(dist, 1)})

        # Case 2: Bus was at this stop and has now departed
        elif dist >= config.STOP_DEPARTURE_RADIUS_METERS and stop["status"] == "arrived":
            events.append({"type": "departed", "stop": stop, "distance_m": round(dist, 1)})

    return events
