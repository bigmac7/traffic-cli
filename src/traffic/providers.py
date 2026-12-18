"""
Authoritative registry of supported routing providers.

This is the single source of truth for which providers `traffic` supports.
Both `config.py` (for resolving the `routingpy` client class) and `geo.py`
(for resolving the travel profile) read from here, so a provider accepted by
`traffic init` is guaranteed to be usable by `Router`.

Each entry maps a canonical key to:
  - ``class_name``: the client class to instantiate.
  - ``module`` (optional): where ``class_name`` lives; defaults to ``routingpy``.
  - ``aliases``: alternative names accepted from the user (case-insensitive).
  - ``profiles``: generic profile name -> provider-specific profile string.
  - ``traffic``: how to get live-traffic durations for the ``car`` profile, or
    ``None`` if the provider has none. Either ``{"profile": <car profile>}``
    (a traffic-aware profile), ``{"departure_time": True}`` (pass the current
    time and read ``duration_in_traffic`` from the Google legs), or
    ``{"routing_preference": ...}`` (Routes API; the client reports the
    free-flow figure as ``static_duration``).
"""

PROVIDERS: dict = {
    "ors": {
        "class_name": "ORS",
        "aliases": ("openrouteservice",),
        "profiles": {"bike": "cycling-regular", "car": "driving-car", "walk": "foot-walking"},
        "traffic": None,
    },
    "graphhopper": {
        "class_name": "Graphhopper",
        "aliases": (),
        "profiles": {"bike": "bike", "car": "car", "walk": "foot"},
        "traffic": None,
    },
    "mapbox": {
        "class_name": "MapboxOSRM",
        "aliases": ("mapboxosrm",),
        "profiles": {"bike": "cycling", "car": "driving", "walk": "walking"},
        "traffic": {"profile": "driving-traffic"},
    },
    "google_maps": {
        "class_name": "Google",
        "aliases": ("google", "googlemaps"),
        "profiles": {"bike": "bicycling", "car": "driving", "walk": "walking"},
        "traffic": {"departure_time": True},
    },
    # Google's Routes API. The legacy Directions API behind `google_maps` can't
    # be enabled on new Cloud projects, so new Google setups should use this.
    "google_routes": {
        "class_name": "GoogleRoutes",
        "module": "traffic.routes",
        "aliases": ("googleroutes", "routes"),
        "profiles": {"bike": "BICYCLE", "car": "DRIVE", "walk": "WALK"},
        "traffic": {"routing_preference": "TRAFFIC_AWARE"},
    },
}


def resolve_provider(name):
    """Resolve a user-supplied provider name to its ``(key, info)`` entry.

    Matches against the canonical key, the ``routingpy`` class name, and any
    registered aliases (all case-insensitive). Returns ``(None, None)`` if the
    name is unknown.
    """
    if not name:
        return None, None
    n = name.lower().strip()
    for key, info in PROVIDERS.items():
        if n == key or n == info["class_name"].lower() or n in info["aliases"]:
            return key, info
    return None, None


def supported_providers():
    """Return the sorted list of canonical provider names, for error messages."""
    return sorted(PROVIDERS)


def avoid_kwargs(key, motorways=False, tolls=False):
    """``directions()`` kwargs that make provider ``key`` avoid motorways and/or tolls."""
    if not (motorways or tolls):
        return {}
    if key == "ors":
        features = ["highways"] * motorways + ["tollways"] * tolls
        return {"options": {"avoid_features": features}}
    if key == "google_maps":
        return {"avoid": ["highways"] * motorways + ["tolls"] * tolls}
    if key == "google_routes":
        modifiers = {"avoidHighways": True} if motorways else {}
        if tolls:
            modifiers["avoidTolls"] = True
        return {"route_modifiers": modifiers}
    if key == "mapbox":
        return {"exclude": ",".join(["motorway"] * motorways + ["toll"] * tolls)}
    if key == "graphhopper":
        rules = [{"if": "road_class == MOTORWAY", "multiply_by": "0"}] * motorways
        rules += [{"if": "toll != NO", "multiply_by": "0"}] * tolls
        return {"custom_model": {"priority": rules}, "ch_disable": True}
    return {}
