# Flightradar24 in your terminal

`fli` is a command-line client for public [Flightradar24](https://www.flightradar24.com) data, built on
the [FlightRadarAPI](https://flightradarapi.readthedocs.io) library. It covers live flights with filters,
airport boards, weather, single flights, aircraft by registration, airlines and aircraft types. Every
command can print a table, JSON or CSV.

```console
$ fli airport arrivals FRA --type A340
Frankfurt Airport arrivals (local time, UTC+01:00)                                                                
                                                                                                                  
 Sched   Flight   From   Origin    Airline                            Type   Aircraft          Reg      Status    
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────── 
 05:25   LH595    ABV    Abuja     Lufthansa (Star Alliance Livery)   A343   Airbus A340-313   D-AIGP   Scheduled 
 07:05   LH591    NBO    Nairobi   Lufthansa                          A343   Airbus A340-313   D-AIGW   Scheduled 
 07:55   LH759    MAA    Chennai   Lufthansa (Star Alliance Livery)   A343   Airbus A340-313   D-AIGV   Scheduled 
 08:15   LH471    YYZ    Toronto   Lufthansa (Star Alliance Livery)   A343   Airbus A340-313   D-AIGN   Scheduled 
 09:00   LH491    SEA    Seattle   Lufthansa                          A343   Airbus A340-313   D-AIGX   Scheduled
```

## Install

Requires Python 3.10+. Install with [pipx](https://pipx.pypa.io) (`brew install pipx`) or [uv](https://docs.astral.sh/uv/),
so `fli` works from any folder:

```sh
pipx install git+https://github.com/ViLsonCake/flightradar-cli
# or, for people who use uv:
uv tool install git+https://github.com/ViLsonCake/flightradar-cli
```

Update with `pipx upgrade fli` (or `uv tool upgrade fli`). For tab completion in your shell, run
`fli --install-completion`.

From a local copy of the repo:

```sh
pipx install --editable .   # global `fli` that picks up your code changes
pip install -e ".[dev]"     # into a virtualenv, plus pytest and ruff
```

## Commands

| Command | What it does |
|---|---|
| `fli flights live [filters]` | Live flights from the feed (see [filters](#filtering-live-flights)) |
| `fli flight get QUERY [--trail]` | One live flight: callsign, flight number, registration or FR24 id |
| `fli airport get CODE [--details]` | Location, timezone, links; `--details` adds ratings, delays, runways |
| `fli airport arrivals CODE` / `departures CODE` | Airport boards in local time, with board filters |
| `fli airport weather CODE` | METAR, wind, temperature, visibility |
| `fli airport list --country NAME` | A country's airports |
| `fli airport disruptions` | Airports with the worst delays right now |
| `fli aircraft get REG` | A tail number's current flight and recent flights |
| `fli aircraft types [QUERY]` | Search the bundled ICAO aircraft type table (offline) |
| `fli aircraft families [QUERY]` | Aircraft families accepted by `--type`, with their codes (offline) |
| `fli airlines list [--search] [--refresh]` / `get CODE` | Airline names and ICAO/IATA codes |
| `fli search QUERY [--kind ...]` | FR24 search: airports, airlines, live flights, schedules, aircraft |
| `fli zones [--tree]` | Zone names for `--zone` |
| `fli most-tracked` | The flights most people are watching |

Run `fli <command> --help` for every option, with examples.

## Output: tables, JSON, CSV

Every command accepts:

| Option | Meaning |
|---|---|
| `--json` / `-o json` | JSON on stdout: an object for one item, an array for lists, `[]` when nothing matches |
| `-o csv` | CSV with a header row |
| `-c, --columns a,b,c` | Pick and order fields. Any JSON field works, e.g. `-c callsign,altitude,latitude` |
| `-u, --units aviation\|metric` | Units for tables, CSV and bare filter values (default: aviation) |
| `-v, --verbose` | Full tracebacks on errors |
| `--timeout`, `--retries` | Request timeout (s) and attempts per request |

How units work:

- **Tables** show converted values, with the unit in the column header: `Alt (ft)` or `Alt (m)`.
- **CSV** numbers are converted too, and the header names the unit: `altitude_ft` or `altitude_m`.
- **JSON** always keeps FR24's raw units, whatever `--units` says, so scripts stay stable: feet, knots, ft/min, Unix
  timestamps, and `distance_km` in kilometres.

stdout carries only data. Spinners, warnings and errors go to stderr, so `fli ... --json | jq` is always safe.

```sh
fli flights live --airline BAW --json | jq '.[] | select(.altitude > 30000) | .callsign'
fli airport arrivals LHR --type A380 -o csv > a380s.csv
fli flight get BAW11 --trail -o csv > track.csv
```

Defaults can come from environment variables: `FLI_OUTPUT`, `FLI_UNITS`, `FLI_TIMEOUT`, `FLI_RETRIES` and
`FLI_DEBUG` (the last one is the same as `--verbose`).

## Filtering live flights

`fli flights live` has two kinds of filters.

**Aircraft** (on `flights live` and on the airport boards). They combine with OR: a flight passes if it matches any.

- `--type FAMILY`: every variant of a family. `Boeing-747`, `boeing 747`, `747` and `B747` all mean the same and
  match B741…B748, BLCF and the rest. Other examples: `A380`, `737-max`, `CRJ`, `E-Jet`, `dreamliner`.
  `fli aircraft families` lists them all.
- `--code CODE`: exact ICAO type codes, e.g. `--code B748` for the 747-8 only. Globs like `'B77*'` are expanded to
  the matching codes.
- `--wide-body`: twin-aisle airliners (747, 767, 777, 787, A300–A380, MD-11, DC-10, L-1011, Il-86/96).
- `--narrow-body`: single-aisle jets, including regional jets (737, 757, A220, A320 family, E-Jets, CRJ, ERJ, …).
  Turboprops (ATR, Dash 8) and military/cargo types (C-17, An-124, …) are in neither; use `--type` for them.

**Sent to FR24** (cheap; use them whenever you can):

- `--airline BAW,DLH`, the aircraft filters above, `--reg G-XLEA`: repeat the option or comma-separate the values.
- Area: `--zone europe.uk.london`, `--bounds N,S,W,E`, or `--near LHR|51.47,-0.45 --radius 30km`.
- `--on-ground` / `--airborne`, plus `--include-vehicles` and `--include-gliders` (both off by default).

**Applied locally:**

- Route: `--from LHR`, `--to JFK`, `--route LHR-JFK`. ICAO codes are converted to IATA.
- Altitude and speed: `--min-alt/--max-alt` (`FL300`, `30000ft`, `9000m`) and `--min-speed/--max-speed`
  (`450kt`, `800kmh`). A bare number uses `--units`.
- `--callsign 'BAW*'`, `--flight-number 'BA1*'`, `--squawk 7700,7600,7500`.

**Then:**

- `--sort altitude|speed|vspeed|distance|callsign|flight|registration|type|airline|origin|destination` and
  `--reverse`. With `--near`, results are sorted by distance by default.
- `--limit N`, and `--count` to print just the number.
- `--details` fetches each shown flight's status and FR24's names (one request per flight).

> FR24 returns at most **1,500 flights per request** without an account. A request with no feed filter, or
> with only local filters, can therefore miss flights. `fli` warns when a response hits that cap; add a type,
> airline or area filter to stay under it.

```sh
fli flights live --near LHR --radius 20km --max-alt 5000ft         # arrivals and departures around Heathrow
fli flights live --zone europe --min-alt FL400 --sort speed --reverse --limit 10
fli flights live --type Boeing-747 --count                          # every 747 variant
fli flights live --code B748                                        # 747-8 only
fli flights live --wide-body --near FRA --radius 30km
fli flights live --type A380 --code A35K                            # A380s plus A350-1000s
fli flights live --airline BAW --route LHR-JFK -c callsign,registration,altitude,latitude,longitude
```

## Airport boards

`arrivals` and `departures` show times in the airport's local time. Filters: the aircraft filters (`--type`, `--code`,
`--wide-body`, `--narrow-body`),
`--airline` (code or part of the name), `--from` / `--to`, `--reg`, `--live` and `--status delayed|landed|canceled`.
With filters, `fli` scans `--pages N` pages of 100 flights (default 3) until `--limit` rows match.

```sh
fli airport arrivals LHR --type A380 --type Boeing-747
fli airport departures EGLL --wide-body --airline BAW --status delayed
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success, including an empty result |
| 1 | Unexpected error |
| 2 | Bad input: invalid code, malformed value, conflicting options |
| 3 | Not found: unknown airport, or a flight that isn't flying |
| 4 | FR24 unreachable, blocking (Cloudflare) or rate limiting |
| 141 | Output pipe closed early (e.g. `\| head`) |

With `--json`, errors are also printed to stderr as `{"error": ..., "code": ..., "hint": ...}`.

## Bundled data

- `fli/data/aircraft_types.json`: ICAO Doc 8643 type designators, with one display name per code, generated by
  `scripts/build_aircraft_types.py`. `scripts/aircraft_overrides.json` holds hand-picked names and FR24/IATA
  aliases.
- `fli/data/aircraft_families.json`: family → category and type codes. The 18 families from the avgeek bot
  (`aircraft-families-codes.json`) plus common narrow-body, regional, turboprop and military families. Edit it
  by hand to add a family or an alias.
- `fli/data/airlines.json`: ICAO → name from `scripts/airlines_seed.json`, merged with FR24's airline list (which
  adds IATA codes), generated by `scripts/build_airlines.py`.
- `fli airlines list --refresh` downloads FR24's current airline list, with fleet sizes, into your user config
  folder and layers it over the bundled table.

## Development

```sh
pytest              # offline tests (FR24 is faked from fixtures in tests/fixtures)
pytest -m live      # smoke tests against the real FR24 API
ruff check fli tests scripts
```

Layout:

| Path | Role |
|---|---|
| `fli/cli/` | Typer commands. `options.py` adds the shared options and maps errors to exit codes |
| `fli/client.py` | The only module that talks to FlightRadarAPI |
| `fli/models.py` | Dataclasses parsed from FR24 payloads, with their column specs |
| `fli/filters.py` | Feed query parameters and local filters |
| `fli/output.py` | Table, JSON and CSV rendering |
| `fli/units.py`, `fli/geo.py`, `fli/lookups.py` | Units, geography and code → name tables |

The data comes from Flightradar24's public website through an unofficial library. Use it within
[FR24's terms](https://www.flightradar24.com/terms-and-conditions).
