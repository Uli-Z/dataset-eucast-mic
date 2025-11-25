#!/usr/bin/env python3
"""Build a self-contained filter HTML with embedded hierarchy data."""
from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).parent
EXPORT_DIR = ROOT / "amr_exports"
MICRO_CSV = EXPORT_DIR / "microorganisms_hierarchy.csv"
AB_CSV = EXPORT_DIR / "antibiotics_hierarchy.csv"
TEMPLATE = ROOT / "demo_filter.html"
OUT = ROOT / "filter.html"


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def build_mo_items(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        display_name = row.get("amr_fullname") or row.get("display_name") or row.get("mo") or ""
        label = display_name or row.get("eucast_name") or row.get("mo") or ""
        gram = row.get("gramstain") or ""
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
                "code": row.get("mo", ""),
                "gram": gram,
                "amr_name": display_name or row.get("mo", ""),
            }
        )
    return items


def build_ab_items(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        label = row.get("name") or row.get("eucast_name") or row.get("ab")
        path = []
        for key in ["group", "atc_group1", "atc_group2"]:
            val = row.get(key)
            if val:
                path.append(val)
        items.append(
            {
                "path": path,
                "label": label,
                "code": row.get("ab", ""),
            }
        )
    return items


def inject_data(template: str, mo_items: list[dict[str, object]], ab_items: list[dict[str, object]]) -> str:
    injection = (
        "<script>\n"
        f"window.MO_ITEMS = {json.dumps(mo_items, ensure_ascii=False)};\n"
        f"window.AB_ITEMS = {json.dumps(ab_items, ensure_ascii=False)};\n"
        "</script>\n"
    )
    # naive inject before closing head
    return template.replace("</head>", injection + "</head>")


def main() -> None:
    if not MICRO_CSV.exists() or not AB_CSV.exists():
        raise SystemExit("Missing hierarchy CSVs in amr_exports/. Run 06_export_amr_hierarchies.py first.")
    tpl = TEMPLATE.read_text(encoding="utf-8")
    mo_items = build_mo_items(load_csv(MICRO_CSV))
    ab_items = build_ab_items(load_csv(AB_CSV))
    html = inject_data(tpl, mo_items, ab_items)
    OUT.write_text(html, encoding="utf-8")
    print(f"Built {OUT} with {len(mo_items)} MO items and {len(ab_items)} AB items.")


if __name__ == "__main__":
    main()
