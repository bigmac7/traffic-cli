"""Tests for the Google Routes API client. HTTP is faked; nothing touches the network."""

import io
import json
import urllib.error

import pytest
from routingpy.exceptions import OverQueryLimit, RouterApiError, RouterServerError, Timeout

from traffic import routes
from traffic.cli import format_error_message

LOCATIONS = [[-1.8904, 52.4862], [-0.1276, 51.5072]]  # [lon, lat], as routingpy takes them


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def http(monkeypatch):
    sent = []
    reply = {"value": {"routes": [{"duration": "1500s", "staticDuration": "1200s", "distanceMeters": 20000}]}}

    def fake_urlopen(request, timeout):
        sent.append(request)
        value = reply["value"]
        if isinstance(value, Exception):
            raise value
        return FakeResponse(json.dumps(value).encode())

    monkeypatch.setattr(routes.urllib.request, "urlopen", fake_urlopen)
    return sent, reply


def http_error(code, body):
    return urllib.error.HTTPError(routes.ENDPOINT, code, "error", {}, io.BytesIO(body.encode()))


# --- request body ---------------------------------------------------------------


def test_traffic_aware_request(http):
    sent, _ = http
    result = routes.GoogleRoutes(api_key="secret").directions(
        locations=LOCATIONS, profile="DRIVE", routing_preference="TRAFFIC_AWARE"
    )
    request = sent[0]
    assert request.full_url == routes.ENDPOINT
    assert request.get_method() == "POST"
    assert request.get_header("X-goog-api-key") == "secret"
    assert request.get_header("X-goog-fieldmask") == routes.FIELD_MASK
    assert "secret" not in request.full_url
    assert json.loads(request.data) == {
        "origin": {"location": {"latLng": {"latitude": 52.4862, "longitude": -1.8904}}},
        "destination": {"location": {"latLng": {"latitude": 51.5072, "longitude": -0.1276}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }
    assert (result.duration, result.static_duration, result.distance) == (1500, 1200, 20000)


def test_stops_are_sent_as_intermediates_in_order(http):
    sent, _ = http
    stops = [LOCATIONS[0], [-1.5197, 52.4068], [-1.0, 52.0], LOCATIONS[1]]
    routes.GoogleRoutes(api_key="k").directions(locations=stops, profile="DRIVE")
    body = json.loads(sent[0].data)
    points = [body["origin"], *body["intermediates"], body["destination"]]
    assert [[p["location"]["latLng"]["longitude"], p["location"]["latLng"]["latitude"]] for p in points] == stops
    assert "routes.legs.duration" in sent[0].get_header("X-goog-fieldmask").split(",")


def test_no_traffic_sends_traffic_unaware(http):
    sent, _ = http
    routes.GoogleRoutes(api_key="k").directions(locations=LOCATIONS, profile="DRIVE")
    assert json.loads(sent[0].data)["routingPreference"] == "TRAFFIC_UNAWARE"


@pytest.mark.parametrize("profile", ["WALK", "BICYCLE"])
def test_no_routing_preference_off_drive(http, profile):
    sent, _ = http
    routes.GoogleRoutes(api_key="k").directions(locations=LOCATIONS, profile=profile)
    body = json.loads(sent[0].data)
    assert body["travelMode"] == profile
    assert "routingPreference" not in body


def test_route_modifiers(http):
    sent, _ = http
    routes.GoogleRoutes(api_key="k").directions(
        locations=LOCATIONS, profile="DRIVE", route_modifiers={"avoidHighways": True, "avoidTolls": True}
    )
    assert json.loads(sent[0].data)["routeModifiers"] == {"avoidHighways": True, "avoidTolls": True}


# --- durations ------------------------------------------------------------------


@pytest.mark.parametrize("value, seconds", [("1234s", 1234), ("0s", 0), ("59.6s", 60), (None, None)])
def test_parse_duration(value, seconds):
    assert routes.parse_duration(value) == seconds


def test_parse_duration_rejects_unknown_format():
    with pytest.raises(ValueError):
        routes.parse_duration("PT20M")


def test_missing_static_duration(http):
    _, reply = http
    reply["value"] = {"routes": [{"duration": "600s"}]}
    result = routes.GoogleRoutes(api_key="k").directions(locations=LOCATIONS, profile="WALK")
    assert (result.duration, result.static_duration) == (600, None)


# --- errors ---------------------------------------------------------------------


def test_empty_response_is_no_route(http):
    _, reply = http
    reply["value"] = {}
    with pytest.raises(RouterApiError) as e:
        routes.GoogleRoutes(api_key="k").directions(locations=LOCATIONS, profile="DRIVE")
    assert format_error_message(e.value)[1] == "no_route"


@pytest.mark.parametrize(
    "code, body, exc_type, kind",
    [
        (403, '{"error": {"code": 403, "message": "Routes API has not been used in project 1 before or it is disabled.", "status": "PERMISSION_DENIED"}}', RouterApiError, "auth"),
        (400, '{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}', RouterApiError, "auth"),
        (429, '{"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}}', OverQueryLimit, "rate_limit"),
        (503, '{"error": {"code": 503, "message": "The service is currently unavailable.", "status": "UNAVAILABLE"}}', RouterServerError, "network"),
    ],
)
def test_http_errors_map_to_kinds(http, code, body, exc_type, kind):
    _, reply = http
    reply["value"] = http_error(code, body)
    with pytest.raises(exc_type) as e:
        routes.GoogleRoutes(api_key="secret").directions(locations=LOCATIONS, profile="DRIVE")
    message, got_kind = format_error_message(e.value)
    assert got_kind == kind
    assert "secret" not in message
    assert "{" not in message  # the human message, not the JSON body


def test_timeout_is_network(http):
    _, reply = http
    reply["value"] = TimeoutError("timed out")
    with pytest.raises(Timeout) as e:
        routes.GoogleRoutes(api_key="k").directions(locations=LOCATIONS, profile="DRIVE")
    assert format_error_message(e.value)[1] == "network"
