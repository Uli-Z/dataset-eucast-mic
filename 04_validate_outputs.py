#!/usr/bin/env python3
"""Validate the EUCAST MIC conversion outputs."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
COMBOS_CSV = SCRIPT_DIR / "mic_combinations.csv"
VALUES_CSV = SCRIPT_DIR / "mic_values.csv"
EXPECTED_DILUTIONS = [
    "0.002",
    "0.004",
    "0.008",
    "0.016",
    "0.03",
    "0.06",
    "0.125",
    "0.25",
    "0.5",
    "1",
    "2",
    "4",
    "8",
    "16",
    "32",
    "64",
    "128",
    "256",
    "512",
]


def load_combos(path: Path) -> Dict[str, Dict[str, str]]:
    combos: Dict[str, Dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            combos[row["combo_id"]] = row
    return combos


def load_values(path: Path) -> Dict[str, Dict[str, int]]:
    data: Dict[str, Dict[str, int]] = defaultdict(dict)
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            combo_id = row["combo_id"]
            dilution = row["dilution_mg_l"]
            count = int(row["count"])
            data[combo_id][dilution] = count
    return data


def validate_dilutions(
    combos: Dict[str, Dict[str, str]],
    values: Dict[str, Dict[str, int]],
) -> List[str]:
    errors: List[str] = []
    for combo_id, combo in combos.items():
        dilution_counts = values.get(combo_id, {})
        missing = [d for d in EXPECTED_DILUTIONS if d not in dilution_counts]
        if missing:
            errors.append(
                f"Combo {combo_id} ({combo['species_name']} + {combo['antibiotic_name']}): "
                f"missing dilution columns {missing}"
            )
    return errors


def validate_counts(
    combos: Dict[str, Dict[str, str]],
    values: Dict[str, Dict[str, int]],
) -> List[str]:
    errors: List[str] = []
    for combo_id, combo in combos.items():
        dilution_counts = values.get(combo_id, {})
        total = sum(dilution_counts.values())
        expected = int(combo["observation_count"])
        if total != expected:
            errors.append(
                f"Combo {combo_id} ({combo['species_name']} + {combo['antibiotic_name']}): "
                f"sum of MIC counts {total} != observation_count {expected}"
            )
    return errors


def validate_ecoff_rules(combos: Dict[str, Dict[str, str]]) -> List[str]:
    errors: List[str] = []
    for combo_id, combo in combos.items():
        annotation = combo["ecoff_annotation"]
        distribution_count = int(combo["distribution_count"])
        if annotation == "less_than_three" and distribution_count >= 3:
            errors.append(
                f"Combo {combo_id} ({combo['species_name']} + {combo['antibiotic_name']}): "
                f"ECOFF annotation less_than_three but distribution_count={distribution_count}"
            )
        if annotation in {"parenthesis", "tentative_ecoff"} and distribution_count < 3:
            errors.append(
                f"Combo {combo_id} ({combo['species_name']} + {combo['antibiotic_name']}): "
                f"ECOFF annotation tentative but distribution_count={distribution_count}"
            )
        if annotation == "forced_ecoff" and distribution_count >= 3:
            errors.append(
                f"Combo {combo_id} ({combo['species_name']} + {combo['antibiotic_name']}): "
                f"ECOFF annotation forced but distribution_count={distribution_count}"
            )
    return errors


def main() -> None:
    combos = load_combos(COMBOS_CSV)
    values = load_values(VALUES_CSV)

    errors: List[str] = []
    errors.extend(validate_dilutions(combos, values))
    errors.extend(validate_counts(combos, values))
    errors.extend(validate_ecoff_rules(combos))

    if errors:
        print("Validation failed with the following issues:")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)

    print("Validation passed: all combinations have complete MIC rows and consistent metadata.")


if __name__ == "__main__":
    main()
