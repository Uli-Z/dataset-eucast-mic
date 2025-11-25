#!/usr/bin/env python3
"""Compute ECOFF-based susceptible fractions per MIC combination.

For each row in mic_combinations.csv with a numeric ECOFF value, this script
aggregates the corresponding MIC distribution in mic_values.csv and computes
the fraction of isolates with MIC values <= ECOFF.

The result is written back into mic_combinations.csv in a new column
`ecoff_fraction` (range 0.0–1.0). Combinations without a usable ECOFF or
without MIC counts keep this column empty.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Tuple


SCRIPT_DIR = Path(__file__).resolve().parent
COMBOS_CSV = SCRIPT_DIR / "mic_combinations.csv"
VALUES_CSV = SCRIPT_DIR / "mic_values.csv"


def load_combos(path: Path) -> Tuple[List[Dict[str, str]], List[str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: List[Dict[str, str]] = list(reader)
        fieldnames = list(reader.fieldnames or [])
    return rows, fieldnames


def load_values(path: Path) -> Dict[str, Dict[float, int]]:
    data: Dict[str, Dict[float, int]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            combo_id = row["combo_id"]
            try:
                dilution = float(row["dilution_mg_l"])
            except ValueError:
                continue
            try:
                count = int(row["count"])
            except ValueError:
                continue
            combo_data = data.setdefault(combo_id, {})
            combo_data[dilution] = combo_data.get(dilution, 0) + count
    return data


def compute_ecoff_fraction_for_combo(
    combo: Dict[str, str],
    dilution_counts: Dict[float, int],
) -> str:
    ecoff_text = (combo.get("ecoff_value") or "").strip()
    if not ecoff_text:
        return ""
    try:
        ecoff = float(ecoff_text)
    except ValueError:
        return ""

    if not dilution_counts:
        return ""

    total = sum(dilution_counts.values())
    if total <= 0:
        return ""

    susceptible = sum(count for dilution, count in dilution_counts.items() if dilution <= ecoff)
    fraction = susceptible / total
    return f"{fraction:.6f}"


def write_combos(path: Path, rows: List[Dict[str, str]], fieldnames: List[str]) -> None:
    path_tmp = path.with_suffix(path.suffix + ".tmp")
    with path_tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    path_tmp.replace(path)


def main() -> None:
    if not COMBOS_CSV.exists() or not VALUES_CSV.exists():
        raise SystemExit("Expected mic_combinations.csv and mic_values.csv to exist. Run 03_convert_html_to_csv.py first.")

    combos, fieldnames = load_combos(COMBOS_CSV)
    values = load_values(VALUES_CSV)

    if "ecoff_fraction" not in fieldnames:
        fieldnames.append("ecoff_fraction")

    updated = 0
    for combo in combos:
        combo_id = combo.get("combo_id", "")
        dilution_counts = values.get(combo_id, {})
        fraction = compute_ecoff_fraction_for_combo(combo, dilution_counts)
        if fraction:
            updated += 1
        combo["ecoff_fraction"] = fraction

    write_combos(COMBOS_CSV, combos, fieldnames)
    print(
        f"Updated {COMBOS_CSV.name}: set ecoff_fraction for {updated} combinations "
        f"out of {len(combos)} total."
    )


if __name__ == "__main__":
    main()

