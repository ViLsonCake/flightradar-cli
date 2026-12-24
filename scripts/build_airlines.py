"""Build fli/data/airlines.json: [{"icao", "iata", "name"}, ...].

Merges two sources:
  * scripts/airlines_seed.json: a broad ICAO -> name table (includes many
    military, cargo and small operators FR24 does not list);
  * FR24's own airline list (FlightRadar24API.get_airlines()), which adds IATA
    codes. Its names win where both have the airline.

Usage:
    python scripts/build_airlines.py            # fetch FR24's list
    python scripts/build_airlines.py --offline  # seed only
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "scripts" / "airlines_seed.json"
OUTPUT = ROOT / "fli" / "data" / "airlines.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--offline", action="store_true", help="Skip FR24 and use the seed table only.")
    args = parser.parse_args()

    merged: dict[str, dict] = {
        icao.upper(): {"icao": icao.upper(), "iata": None, "name": name}
        for icao, name in json.loads(SEED.read_text()).items()
    }

    if not args.offline:
        from FlightRadarAPI import FlightRadar24API

        for airline in FlightRadar24API().get_airlines():
            icao, iata, name = airline.get("ICAO"), airline.get("IATA"), airline.get("Name")
            if not icao or not name:
                continue
            merged[icao.upper()] = {"icao": icao.upper(), "iata": iata.upper() if iata else None, "name": name}

    rows = sorted(merged.values(), key=lambda a: a["icao"])
    lines = ",\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    OUTPUT.write_text(f"[\n{lines}\n]\n")
    with_iata = sum(1 for a in rows if a["iata"])
    print(f"Wrote {len(rows)} airlines ({with_iata} with IATA codes) to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
