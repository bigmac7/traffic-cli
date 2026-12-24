# TODO

## 1. Check `google_routes` against the live Routes API

`google_routes` (see `src/traffic/routes.py`) is covered by tests with faked
HTTP only. Before a release, run it once with a real key:

- `traffic --json` with the `car` profile returns `traffic_aware: true` and a
  `duration_free_flow_seconds`, and `--no-traffic`, `--no-motorways` and
  `--no-tolls` give sensible results.
- A multi-stop trip (`traffic --json a to b to c`) returns one leg per hop, and
  the legs add up to the total.
- A key for a project without Routes API enabled gives an `auth` error whose
  message tells the user to enable it.
- Check the billing report: `--no-traffic` (with or without the avoid flags)
  should show as *Compute Routes Essentials*. Google's SKU list names
  `TRAFFIC_AWARE` as a Pro trigger and doesn't list `avoidTolls` or
  `avoidHighways` as Pro or Enterprise triggers.

## 2. Retire `google_maps` when Google does

`google_maps` stays on the legacy Directions API so existing setups keep
working. When Google announces a shutdown date, point `google_maps` users at
`traffic set provider_name google_routes` (or switch it over automatically).
