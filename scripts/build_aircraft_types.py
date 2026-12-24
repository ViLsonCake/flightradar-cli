"""Build fli/data/aircraft_types.json from ICAO Doc 8643 (aircraft type designators).

ICAO lists several variants per designator (e.g. B748: "747-8", "747-8 BBJ",
"VC-25B"). This picks one display name per code, preferring in order:
  1. the model name that contains most of the designator (PC12 -> "PC-12", not "U-28");
  2. a model name several manufacturers share (F16 -> "F-16 Fighting Falcon");
  3. the manufacturer with the most designators overall (C172 -> CESSNA);
  4. the shortest model name. Names in scripts/aircraft_overrides.json
replace the generated ones, and codes ICAO does not list there (FR24/IATA aliases
such as "74F") are added as name-only entries.

Usage:
    python scripts/build_aircraft_types.py                 # download from ICAO
    python scripts/build_aircraft_types.py --source types.json
"""

import argparse
import json
import re
import urllib.request
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ICAO_URL = "https://doc8643.icao.int/external/aircrafttypes"
ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "fli" / "data" / "aircraft_types.json"
OVERRIDES = ROOT / "scripts" / "aircraft_overrides.json"

_KEEP_UPPER = {"ATR", "BAE", "IAI", "PZL", "MBB", "CASA", "AVIC", "HAL", "SOCATA", "EADS", "AIDC", "CAC", "KAI",
               "SAIC", "COMAC", "AASI", "ICON", "FFA", "MD", "HB", "UTVA", "CZAW", "ISSOIRE", "TL", "SG"}
_SMALL = {"DE", "DA", "DI", "OF", "AND", "LA", "LE", "VON", "DU", "DEL", "VAN"}


def download() -> list[dict]:
    request = urllib.request.Request(ICAO_URL, data=b"", method="POST", headers={"User-Agent": "fli-build-script"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def manufacturer_name(raw: str) -> str:
    def word(w: str) -> str:
        if w in _KEEP_UPPER or (len(w) <= 3 and w not in _SMALL and not re.search(r"[AEIOUY]", w)):
            return w
        return "-".join(part.capitalize() for part in w.split("-"))

    name = " ".join(word(w) for w in raw.split())
    return name.replace("Mcdonnell", "McDonnell").replace("Mcdonnell-douglas", "McDonnell Douglas")


def model_name(manufacturer: str, model: str) -> str:
    if manufacturer.upper().startswith("AIRBUS"):
        model = re.sub(r"^A-(\d)", r"A\1", model)
    # "ATR" + "ATR-72-600" -> "ATR 72-600"
    first = manufacturer.split()[0]
    if model.upper().startswith(first.upper()) and len(model) > len(first):
        model = model[len(first):].lstrip(" -") or model
    return model


def coverage(code: str, model: str) -> float:
    """Share of the designator's characters found, in order, in the model name."""
    alnum = re.sub(r"[^A-Z0-9]", "", model.upper())
    matched = sum(block.size for block in SequenceMatcher(None, code, alnum).get_matching_blocks())
    return matched / len(code)


def build(entries: list[dict], overrides: dict[str, str]) -> dict[str, dict]:
    by_code: dict[str, list[dict]] = defaultdict(list)
    for entry in entries:
        by_code[entry["Designator"]].append(entry)

    weight = Counter()
    for variants in by_code.values():
        for manufacturer in {v["ManufacturerCode"] for v in variants}:
            weight[manufacturer] += 1

    result: dict[str, dict] = {}
    for code, variants in by_code.items():
        preferred = [v for v in variants if not v.get("ShowInPart3Only")] or variants
        shared = Counter(v["ModelFullName"] for v in preferred)
        best = min(preferred, key=lambda v: (
            -coverage(code, v["ModelFullName"]),
            -shared[v["ModelFullName"]],
            -weight[v["ManufacturerCode"]],
            len(v["ModelFullName"]),
            v["ModelFullName"],
        ))
        manufacturer = manufacturer_name(best["ManufacturerCode"])
        model = model_name(manufacturer, best["ModelFullName"])
        engines = best.get("EngineCount")
        result[code] = {
            "name": f"{manufacturer} {model}",
            "manufacturer": manufacturer,
            "model": model,
            "kind": best.get("AircraftDescription") or None,
            "engines": int(engines) if str(engines).isdigit() else None,
            "engine_type": best.get("EngineType") or None,
            "wtc": best.get("WTC") or None,
        }

    for code, name in overrides.items():
        if code in result:
            result[code]["name"] = name
        else:
            result[code] = {"name": name, "manufacturer": None, "model": None, "kind": None,
                            "engines": None, "engine_type": None, "wtc": None}
    return dict(sorted(result.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, help="Use a saved ICAO JSON file instead of downloading.")
    args = parser.parse_args()

    entries = json.loads(args.source.read_text()) if args.source else download()
    overrides = json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    types = build(entries, overrides)
    lines = ",\n".join(f"{json.dumps(code)}: {json.dumps(info, ensure_ascii=False)}" for code, info in types.items())
    OUTPUT.write_text(f"{{\n{lines}\n}}\n")
    print(f"Wrote {len(types)} aircraft types to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
