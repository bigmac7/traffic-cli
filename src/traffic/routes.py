"""
A small client for Google's Routes API (``computeRoutes``).

``routingpy`` 1.3 only speaks Google's legacy Directions API, which can no
longer be enabled on new Google Cloud projects. This client covers the one
call `traffic` needs and mirrors the ``routingpy`` interface that ``Router``
uses: ``GoogleRoutes(api_key=...).directions(locations=..., profile=...)``
returns an object with ``duration`` (seconds) and ``raw``.

Failures are raised as ``routingpy`` exceptions so ``format_error_message``
classifies them like every other provider's.
"""

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from routingpy.exceptions import OverQueryLimit, RouterApiError, RouterServerError, Timeout

ENDPOINT = "https://routes.googleapis.com/directions/v2:computeRoutes"
# The Routes API requires a field mask. Asking only for these keeps the
# request on the cheapest SKU the other options allow.
FIELD_MASK = "routes.duration,routes.staticDuration,routes.distanceMeters,routes.legs.duration"
# routingPreference may only be sent with these travel modes; the API rejects
# it for WALK and BICYCLE.
_TRAFFIC_MODES = ("DRIVE", "TWO_WHEELER")


@dataclass
class RoutesResult:
    duration: int
    static_duration: int = None
    distance: int = None
    raw: dict = field(default_factory=dict)


def parse_duration(value):
    """Parse a Routes API duration such as ``"1234s"`` or ``"1234.5s"`` into whole seconds."""
    if value is None:
        return None
    text = str(value).strip()
    if not text.endswith("s"):
        raise ValueError(f"Unexpected duration format from the Routes API: {value!r}")
    return int(round(float(text[:-1])))


def _waypoint(lon, lat):
    return {"location": {"latLng": {"latitude": lat, "longitude": lon}}}


def build_request(locations, profile, routing_preference=None, route_modifiers=None):
    """Build the ``computeRoutes`` body. ``locations`` are ``[lon, lat]`` pairs, as in ``routingpy``."""
    origin, *stops, destination = [_waypoint(lon, lat) for lon, lat in locations]
    body = {"origin": origin, "destination": destination, "travelMode": profile}
    if stops:
        body["intermediates"] = stops
    if profile in _TRAFFIC_MODES:
        body["routingPreference"] = routing_preference or "TRAFFIC_UNAWARE"
    if route_modifiers:
        body["routeModifiers"] = dict(route_modifiers)
    return body


class GoogleRoutes:
    def __init__(self, api_key, timeout=30):
        self.api_key = api_key
        self.timeout = timeout

    def directions(self, locations, profile, routing_preference=None, route_modifiers=None):
        body = build_request(locations, profile, routing_preference, route_modifiers)
        request = urllib.request.Request(
            ENDPOINT,
            data=json.dumps(body).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                # Sent as a header, so the key never appears in a URL or an error message.
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = json.loads(response.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            if e.code == 429:
                raise OverQueryLimit(e.code, text) from None
            if e.code >= 500:
                raise RouterServerError(e.code, text) from None
            raise RouterApiError(e.code, text) from None
        except (TimeoutError, socket.timeout) as e:
            raise Timeout() from e

        routes = raw.get("routes") or []
        if not routes:
            # An empty response means the API found no route.
            raise RouterApiError(404, "No route found between these locations")
        route = routes[0]
        return RoutesResult(
            duration=parse_duration(route.get("duration")),
            static_duration=parse_duration(route.get("staticDuration")),
            distance=route.get("distanceMeters"),
            raw=raw,
        )
