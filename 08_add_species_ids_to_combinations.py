#!/usr/bin/env python3
"""Add species_ids from species_eucast_with_amr.csv to mic_combinations.csv.

This script joins mic_combinations.csv with species_eucast_with_amr.csv,
using (species_amr_mo, species_name, phenotype) as the primary key, and
adds a new column `species_id` to mic_combinations.csv. Existing columns,
including ecoff_fraction, are preserved.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Tuple


SCRIPT_DIR = Path(__file__).resolve().parent
SPECIES_CSV = SCRIPT_DIR / "species_eucast_with_amr.csv"
COMBOS_CSV = SCRIPT_DIR / "mic_combinations.csv"


def load_species_index(path: Path) -> Dict[Tuple[str, str, str], str]:
    index: Dict[Tuple[str, str, str], str] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            species_id = (row.get("species_id") or "").strip()
            name = (row.get("species_name") or "").strip()
            mo = (row.get("amr_mo") or "").strip()
            phenotype = (row.get("phenotype") or "").strip()
            if not species_id or not mo or not name:
                continue
            key = (mo, name, phenotype)
            if key in index and index[key] != species_id:
                # ambiguous mapping; keep first, but note
                # (no print here to keep script quiet by default)
                continue
            index[key] = species_id
    return index


def add_species_ids(species_index: Dict[Tuple[str, str, str], str]) -> None:
    with COMBOS_CSV.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: List[Dict[str, str]] = list(reader)
        fieldnames = list(reader.fieldnames or [])

    if "species_id" not in fieldnames:
        # insert right after combo_id if present, else at beginning
        if "combo_id" in fieldnames:
            idx = fieldnames.index("combo_id") + 1
            fieldnames.insert(idx, "species_id")
        else:
            fieldnames.insert(0, "species_id")

    updated = 0
    missing = 0
    for row in rows:
        mo = (row.get("species_amr_mo") or "").strip()
        name = (row.get("species_name") or "").strip()
        phenotype = (row.get("phenotype") or "").strip()
        key = (mo, name, phenotype)
        species_id = species_index.get(key)
        if not species_id and phenotype:
            # fallback: ignore phenotype in join
            key2 = (mo, name, "")
            species_id = species_index.get(key2)
        if species_id:
            row["species_id"] = species_id
            updated += 1
        else:
            # keep existing species_id if already present, otherwise leave empty
            row.setdefault("species_id", "")
            missing += 1

    tmp_path = COMBOS_CSV.with_suffix(COMBOS_CSV.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    tmp_path.replace(COMBOS_CSV)

    print(
        f"Updated {COMBOS_CSV.name}: set species_id for {updated} combinations, "
        f"{missing} without match (left empty or unchanged)."
    )


def main() -> None:
    if not SPECIES_CSV.exists() or not COMBOS_CSV.exists():
        raise SystemExit("Expected species_eucast_with_amr.csv and mic_combinations.csv to exist.")

    species_index = load_species_index(SPECIES_CSV)
    if not species_index:
        raise SystemExit("No species entries with IDs and AMR codes found in species_eucast_with_amr.csv.")

    add_species_ids(species_index)


if __name__ == "__main__":
    main()

