#!/usr/bin/env python3
"""Export microorganism and antibiotic hierarchies using AMR (via rpy2) with progress bars."""
from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, List

try:
    from tqdm import tqdm  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    def tqdm(iterable: Iterable, **_: Any) -> Iterable:
        return iterable

try:
    from rpy2.robjects import StrVector
    from rpy2.robjects import r
    from rpy2.robjects.packages import importr
except ImportError as exc:  # pragma: no cover - runtime guard
    raise SystemExit(
        "rpy2 is required. Install with: pip install rpy2"
    ) from exc


PROJECT_ROOT = Path(__file__).resolve().parent
SPECIES_PATH = PROJECT_ROOT / "species_eucast_with_amr.csv"
COMBINATIONS_PATH = PROJECT_ROOT / "mic_combinations.csv"
EXPORT_DIR = PROJECT_ROOT / "amr_exports"


def log(message: str) -> None:
    print(message, flush=True)


def read_existing(path: Path, key_field: str) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return {row.get(key_field, ""): row for row in reader if row.get(key_field)}


def log(message: str) -> None:
    print(message, flush=True)


def read_csv(path: Path) -> List[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def get_str(entry: Any, key: str) -> str:
    """Safe string extractor from an R list-like object."""
    try:
        value = entry.rx2(key)
    except Exception:
        return ""
    if len(value) == 0:
        return ""
    val = str(value[0])
    if val == "NA":
        return ""
    return val


def sum_numeric(values: Iterable[str]) -> float:
    total = 0.0
    for v in values:
        try:
            total += float(v)
        except (TypeError, ValueError):
            continue
    return total


def export_microorganisms(amr: Any, species_rows: List[dict[str, str]], combo_rows: List[dict[str, str]]) -> None:
    """Export microorganism hierarchy rows per dataset species (subtype).

    Each row in species_eucast_with_amr.csv becomes one hierarchy entry,
    even if multiple rows share the same AMR mo code. The AMR taxonomy
    (kingdom/phylum/...) is looked up per distinct mo code, but the
    original dataset ID and name are kept for filtering and display.
    """
    used_mo_codes = {row["species_amr_mo"] for row in combo_rows if row.get("species_amr_mo")}
    if not used_mo_codes:
        raise SystemExit("No AMR microorganism codes found in mic_combinations.csv")

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORT_DIR / "microorganisms_hierarchy.csv"

    # Aggregated observation counts per AMR mo code (for info only)
    obs_counts: defaultdict[str, float] = defaultdict(float)
    for row in combo_rows:
        obs_counts[row.get("species_amr_mo", "")] += float(row.get("observation_count") or 0)

    mo_codes = sorted(used_mo_codes)

    log(f"Fetching microorganism hierarchy for {len(mo_codes)} codes (one request per code)...")
    # R helper that always returns a list with the expected fields (empty strings on error)
    safe_mo_info_one = r(
        """
        function(code) {
          fields <- c("mo","rank","gramstain","kingdom","phylum","class","order","family","genus","species","subspecies","fullname")
          res <- tryCatch(AMR::mo_info(code), error = function(e) NULL)
          out <- as.list(setNames(rep("", length(fields)), fields))
          out[["mo"]] <- code
          if (!is.null(res) && length(res) > 0) {
            for (f in fields) {
              if (!is.null(res) && f %in% names(res) && !is.null(res[[f]]) && length(res[[f]]) > 0) {
                out[[f]] <- as.character(res[[f]][1])
              }
            }
            # if mo_info named the entry (when length(code) > 1), use that, else fall back to mo name from res
            if (!is.null(names(res)) && length(names(res)) == 1 && !is.na(names(res))) {
              out[["display_name"]] <- names(res)[1]
            } else if (!is.null(res[["fullname"]])) {
              out[["display_name"]] <- as.character(res[["fullname"]][1])
            } else {
              out[["display_name"]] <- code
            }
          } else {
            out[["display_name"]] <- code
          }
          out
        }
        """
    )
    # Fetch taxonomy once per AMR code
    taxonomy_by_mo: dict[str, dict[str, str]] = {}
    for mo in tqdm(mo_codes, desc="Microorganisms", unit="code"):
        log(f"[Microorganisms] {mo}")
        entry = safe_mo_info_one(mo)
        if entry is None:
            log(f"[WARN] mo_info returned no data for {mo}, using bare code.")
            taxonomy = {
                "display_name": mo,
                "amr_fullname": "",
                "rank": "",
                "gramstain": "",
                "kingdom": "",
                "phylum": "",
                "class": "",
                "order": "",
                "family": "",
                "genus": "",
                "species": "",
                "subspecies": "",
            }
        else:
            taxonomy = {
                "display_name": get_str(entry, "display_name") or mo,
                "amr_fullname": get_str(entry, "fullname"),
                "rank": get_str(entry, "rank"),
                "gramstain": get_str(entry, "gramstain"),
                "kingdom": get_str(entry, "kingdom"),
                "phylum": get_str(entry, "phylum"),
                "class": get_str(entry, "class"),
                "order": get_str(entry, "order"),
                "family": get_str(entry, "family"),
                "genus": get_str(entry, "genus"),
                "species": get_str(entry, "species"),
                "subspecies": get_str(entry, "subspecies"),
            }

            sci_name = " ".join(
                part
                for part in [
                    taxonomy.get("genus", ""),
                    taxonomy.get("species", ""),
                    taxonomy.get("subspecies", ""),
                ]
                if part
            ).strip()
            if not taxonomy.get("display_name") or taxonomy["display_name"].startswith("B_") or taxonomy["display_name"] == mo:
                if sci_name:
                    taxonomy["display_name"] = sci_name
            if not taxonomy.get("amr_fullname") and sci_name:
                taxonomy["amr_fullname"] = sci_name

        taxonomy_by_mo[mo] = taxonomy

    fieldnames = [
        "species_id",
        "species_name",
        "phenotype",
        "mo",
        "display_name",
        "amr_fullname",
        "rank",
        "gramstain",
        "kingdom",
        "phylum",
        "class",
        "order",
        "family",
        "genus",
        "species",
        "subspecies",
        "observation_total",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()

        # One row per species entry (subtype) from the dataset
        written = 0
        for row in species_rows:
            species_id = row.get("species_id", "").strip()
            mo = row.get("amr_mo", "").strip()
            if not species_id or not mo or mo not in taxonomy_by_mo:
                continue

            taxonomy = taxonomy_by_mo.get(mo, {})
            species_name = row.get("species_name", "").strip()
            phenotype = row.get("phenotype", "").strip()

            writer.writerow(
                {
                    "species_id": species_id,
                    "species_name": species_name,
                    "phenotype": phenotype,
                    "mo": mo,
                    "display_name": taxonomy.get("display_name", mo),
                    "amr_fullname": taxonomy.get("amr_fullname", ""),
                    "rank": taxonomy.get("rank", ""),
                    "gramstain": taxonomy.get("gramstain", ""),
                    "kingdom": taxonomy.get("kingdom", ""),
                    "phylum": taxonomy.get("phylum", ""),
                    "class": taxonomy.get("class", ""),
                    "order": taxonomy.get("order", ""),
                    "family": taxonomy.get("family", ""),
                    "genus": taxonomy.get("genus", ""),
                    "species": taxonomy.get("species", ""),
                    "subspecies": taxonomy.get("subspecies", ""),
                    "observation_total": obs_counts.get(mo, 0),
                }
            )
            written += 1
        log(f"Wrote {out_path} ({written} rows)")


def export_antibiotics(amr: Any, combo_rows: List[dict[str, str]]) -> None:
    antibiotic_names = sorted({row["antibiotic_name"] for row in combo_rows if row.get("antibiotic_name")})
    if not antibiotic_names:
        raise SystemExit("No antibiotic names found in mic_combinations.csv")

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORT_DIR / "antibiotics_hierarchy.csv"

    # Lookups for EUCAST names/codes
    ab_lookup = {
        row["antibiotic_amr_code"]: row.get("antibiotic_name", "")
        for row in combo_rows
        if row.get("antibiotic_amr_code")
    }

    obs_counts: defaultdict[str, float] = defaultdict(float)
    dist_counts: defaultdict[str, float] = defaultdict(float)
    for row in combo_rows:
        ab = row.get("antibiotic_amr_code", "")
        obs_counts[ab] += float(row.get("observation_count") or 0)
        dist_counts[ab] += float(row.get("distribution_count") or 0)

    all_ab_codes = sorted({row["antibiotic_amr_code"] for row in combo_rows if row.get("antibiotic_amr_code")})

    log(f"Fetching antibiotic hierarchy for {len(all_ab_codes)} codes...")
    fetched_rows: dict[str, dict[str, Any]] = {}
    if all_ab_codes:
        details = amr.ab_info(StrVector(all_ab_codes))
        for idx in range(len(details.rx2("ab"))):
            ab = str(details.rx2("ab")[idx])
            fetched_rows[ab] = {
                "name": str(details.rx2("name")[idx]),
                "group": str(details.rx2("group")[idx]),
                "atc_group1": str(details.rx2("atc_group1")[idx]),
                "atc_group2": str(details.rx2("atc_group2")[idx]),
            }

    fieldnames = [
        "ab",
        "name",
        "group",
        "atc_group1",
        "atc_group2",
        "eucast_name",
        "observation_total",
        "distribution_total",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for ab in all_ab_codes:
            taxonomy = fetched_rows.get(ab) or {}
            row = {
                "ab": ab,
                "name": taxonomy.get("name", ""),
                "group": taxonomy.get("group", ""),
                "atc_group1": taxonomy.get("atc_group1", ""),
                "atc_group2": taxonomy.get("atc_group2", ""),
                "eucast_name": ab_lookup.get(ab, ""),
                "observation_total": obs_counts.get(ab, 0),
                "distribution_total": dist_counts.get(ab, 0),
            }
            writer.writerow(row)
            handle.flush()
    log(f"Wrote {out_path} ({len(all_ab_codes)} rows)")


def main() -> None:
    if not SPECIES_PATH.exists():
        raise SystemExit(f"Missing {SPECIES_PATH}")
    if not COMBINATIONS_PATH.exists():
        raise SystemExit(f"Missing {COMBINATIONS_PATH}")

    species_rows = read_csv(SPECIES_PATH)
    combo_rows = read_csv(COMBINATIONS_PATH)

    log("Loading AMR package via rpy2 ...")
    amr = importr("AMR")
    log("AMR package loaded.")

    export_microorganisms(amr, species_rows, combo_rows)
    export_antibiotics(amr, combo_rows)
    log(f"Done. Outputs in {EXPORT_DIR}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Interrupted")
