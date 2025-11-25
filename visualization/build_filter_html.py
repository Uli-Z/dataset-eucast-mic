#!/usr/bin/env python3
"""Build a self-contained filter HTML with embedded hierarchy data."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).parent
PROJECT_ROOT = ROOT.parent
EXPORT_DIR = PROJECT_ROOT / "amr_exports"
MICRO_CSV = EXPORT_DIR / "microorganisms_hierarchy.csv"
AB_CSV = EXPORT_DIR / "antibiotics_hierarchy.csv"
COMBOS_CSV = PROJECT_ROOT / "mic_combinations.csv"
TEMPLATE = ROOT / "demo_filter.html"
OUT = ROOT / "filter.html"


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def build_mo_items(rows: list[dict[str, str]], stats: dict[str, dict[str, float]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        dataset_id = row.get("species_id") or row.get("mo") or ""
        display_name = row.get("species_name") or row.get("amr_fullname") or row.get("display_name") or row.get("mo") or ""
        label = display_name or row.get("mo") or ""
        gram = row.get("gramstain") or ""
        mo_code = row.get("mo", "")
        stat = stats.get(dataset_id, {})
        path: list[str] = []
        # Top-Level: Gram-positive / Gram-negative
        if gram:
            path.append(gram)
        # Dann kompakt: nur Familie/Genus (kein kingdom/phylum/class/order)
        for key in ["family", "genus"]:
            val = row.get(key)
            if val:
                path.append(val)
        # species/subspecies typically in label; skip to avoid duplicate leaf
        items.append(
            {
                "path": path,
                "label": label,
                "code": dataset_id,
                "mo_code": mo_code,
                "gram": gram,
                "amr_name": display_name or mo_code,
                "combo_count": int(stat.get("combos", 0)),
                "observation_count": int(stat.get("observations", 0)),
                "rank_index": int(stat.get("rank_index", 0)),
                "rank_pct": float(stat.get("rank_pct", 100.0)),
            }
        )
    return items


def build_ab_items(rows: list[dict[str, str]], stats: dict[str, dict[str, float]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        label = row.get("name") or row.get("eucast_name") or row.get("ab")
        path = []
        group = row.get("group")
        if group:
            path.append(group)
        code = row.get("ab", "")
        stat = stats.get(code, {})
        items.append(
            {
                "path": path,
                "label": label,
                "code": code,
                "combo_count": int(stat.get("combos", 0)),
                "observation_count": int(stat.get("observations", 0)),
                "rank_index": int(stat.get("rank_index", 0)),
                "rank_pct": float(stat.get("rank_pct", 100.0)),
            }
        )
    return items


def inject_data(
    template: str,
    mo_items: list[dict[str, object]],
    ab_items: list[dict[str, object]],
    combo_matrix: dict[str, dict[str, dict[str, float]]],
) -> str:
    injection = (
        "<script>\n"
        f"window.MO_ITEMS = {json.dumps(mo_items, ensure_ascii=False)};\n"
        f"window.AB_ITEMS = {json.dumps(ab_items, ensure_ascii=False)};\n"
        f"window.COMBO_MATRIX = {json.dumps(combo_matrix, ensure_ascii=False)};\n"
        "</script>\n"
    )
    # naive inject before closing head
    return template.replace("</head>", injection + "</head>")


def compute_stats(path: Path, code_col: str) -> dict[str, dict[str, float]]:
    df = pd.read_csv(path)
    if code_col not in df.columns:
        return {}
    df["observation_count"] = pd.to_numeric(df.get("observation_count"), errors="coerce").fillna(0).astype(int)
    grouped = (
        df[df[code_col].notna()]
        .groupby(code_col)
        .agg(combos=("combo_id", "count"), observations=("observation_count", "sum"))
        .reset_index()
    )
    grouped = grouped.sort_values(["combos", "observations"], ascending=[False, False], kind="mergesort")
    stats: dict[str, dict[str, float]] = {}
    total = len(grouped)
    for idx, row in grouped.reset_index(drop=True).iterrows():
        rank_index = idx + 1
        rank_pct = (rank_index / total) * 100 if total else 100.0
        code = str(row[code_col])
        stats[code] = {
            "combos": int(row["combos"]),
            "observations": int(row["observations"]),
            "rank_index": rank_index,
            "rank_pct": rank_pct,
        }
    return stats


def sort_items(items: list[dict[str, object]]) -> list[dict[str, object]]:
    return sorted(
        items,
        key=lambda it: (
            -1 * it.get("combo_count", 0),
            -1 * it.get("observation_count", 0),
            it.get("label", ""),
        ),
    )


def load_combo_matrix(path: Path) -> dict[str, dict[str, dict[str, float]]]:
    """Return nested mapping species_id -> antibiotic_code -> metrics.

    Currently exposes:
      - fraction: ecoff_fraction (0.0–1.0)
      - observations: observation_count (int)
      - ecoff: numeric ECOFF value (float)
    """
    matrix: dict[str, dict[str, dict[str, float]]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            species_id = (row.get("species_id") or "").strip()
            ab = (row.get("antibiotic_amr_code") or "").strip()
            if not species_id or not ab:
                continue

            frac_text = (row.get("ecoff_fraction") or "").strip()
            if not frac_text:
                continue
            try:
                fraction = float(frac_text)
            except ValueError:
                continue
            if not (0.0 <= fraction <= 1.0):
                continue

            ecoff_val = row.get("ecoff_value") or ""
            try:
                ecoff = float(ecoff_val) if ecoff_val else 0.0
            except ValueError:
                ecoff = 0.0

            obs_text = row.get("observation_count") or "0"
            try:
                observations = int(obs_text)
            except ValueError:
                observations = 0

            by_ab = matrix.setdefault(species_id, {})
            by_ab[ab] = {
                "fraction": fraction,
                "observations": float(observations),
                "ecoff": ecoff,
            }

    return matrix


def compute_links(path: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    mo_to_ab: dict[str, set[str]] = {}
    ab_to_mo: dict[str, set[str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            mo = row.get("species_amr_mo") or ""
            ab = row.get("antibiotic_amr_code") or ""
            if not mo or not ab:
                continue
            mo_to_ab.setdefault(mo, set()).add(ab)
            ab_to_mo.setdefault(ab, set()).add(mo)
    # convert sets to sorted lists for JSON
    return (
        {k: sorted(v) for k, v in mo_to_ab.items()},
        {k: sorted(v) for k, v in ab_to_mo.items()},
    )


def main() -> None:
    if not MICRO_CSV.exists() or not AB_CSV.exists():
        raise SystemExit("Missing hierarchy CSVs in amr_exports/. Run 06_export_amr_hierarchies.py first.")
    if not COMBOS_CSV.exists():
        raise SystemExit("Missing mic_combinations.csv. Run the ETL before building the filter HTML.")

    ab_stats = compute_stats(COMBOS_CSV, "antibiotic_amr_code")
    # For microorganisms we now rank per dataset species_id (subtype),
    # not per AMR mo code, so that rare ATCC strains are treated as
    # infrequent even if they share the same mo code.
    mo_stats = compute_stats(COMBOS_CSV, "species_id")
    combo_matrix = load_combo_matrix(COMBOS_CSV)

    tpl = TEMPLATE.read_text(encoding="utf-8")
    mo_items = sort_items(build_mo_items(load_csv(MICRO_CSV), mo_stats))
    ab_items = sort_items(build_ab_items(load_csv(AB_CSV), ab_stats))
    html = inject_data(tpl, mo_items, ab_items, combo_matrix)
    OUT.write_text(html, encoding="utf-8")
    print(f"Built {OUT} with {len(mo_items)} MO items and {len(ab_items)} AB items.")


if __name__ == "__main__":
    main()
