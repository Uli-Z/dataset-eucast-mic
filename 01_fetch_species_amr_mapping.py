#!/usr/bin/env python3
"""Fetch EUCAST MIC species list and map to AMR mo codes.

Dieses Skript ist der erste Schritt der EUCAST-MIC-Pipeline:

- Liest die bereits heruntergeladene MIC-EUCAST-Suchseite (`257.html`)
  aus dem Projektwurzelverzeichnis.
- Extrahiert die Species-Liste aus dem `<select id="search_species">`
  (EUCAST-ID + Klartextname).
- Löst alle Species-Namen in einem Rutsch über das AMR-Paket
  (via rpy2 / `as_mo()`) zu AMR-`mo`-Codes auf.
- Leitet einfache Phänotypen ab: für alle EUCAST-Namen mit gleichem
  `amr_mo` wird der kürzeste Name als Basis genommen; der Rest der
  Zeichenkette wird – bereinigt – als `phenotype` gespeichert.

Ausgabe:
- `dataset-eucast-mic/species_eucast_raw.csv`
    Spalten: `species_id`, `species_name`
- `dataset-eucast-mic/species_eucast_with_amr.csv`
    Spalten: `species_id`, `species_name`, `amr_mo`, `phenotype`
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import requests
from bs4 import BeautifulSoup  # type: ignore[import]
from rpy2.robjects import StrVector, r  # type: ignore[import]
from rpy2.robjects.packages import importr  # type: ignore[import]


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "dataset-eucast-mic"
SEARCH_URL = "https://mic.eucast.org/search/"
PHENOTYPE_TOKENS = [
    "beta lactamase pos",
    "beta lactamase neg",
]
TRAILING_TOKENS = {"eucast", "sc"}

def load_html() -> str:
    """Download the current MIC EUCAST search page."""

    response = requests.get(SEARCH_URL, timeout=30)
    response.raise_for_status()
    return response.text


def extract_species(html_text: str) -> List[Tuple[str, str]]:
    soup = BeautifulSoup(html_text, "html.parser")
    select = soup.find("select", id="search_species")
    if select is None:
        raise RuntimeError("Could not find <select id='search_species'> in 257.html")

    species: List[Tuple[str, str]] = []
    for option in select.find_all("option"):
        value = (option.get("value") or "").strip()
        if not value or value == "-1":
            continue
        name = " ".join(option.get_text(strip=True).split())
        if not name:
            continue
        species.append((value, name))
    return species


def write_raw_species(path: Path, species: Iterable[Tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["species_id", "species_name"])
        for species_id, name in species:
            writer.writerow([species_id, name])


def sanitize_for_matching(name: str) -> Tuple[str, List[str]]:
    """Strip EUCAST-specific suffixes and collect phenotype tags."""

    phenotype_tags: List[str] = []
    working = name
    for token in PHENOTYPE_TOKENS:
        if token in working:
            working = working.replace(token, "").strip()
            phenotype_tags.append(token.replace("beta ", "beta-"))
    for suffix in TRAILING_TOKENS:
        if working.lower().endswith(suffix):
            working = working[: -len(suffix)].strip()
    return working, phenotype_tags


def resolve_single_amr_mo(name: str) -> Tuple[str, List[str]]:
    """Resolve a single species name to an AMR mo code with fallback.

    Strategie:
    - Versuche zuerst den vollständigen Namen mit AMR::as_mo().
    - Falls der Code NA/NULL/UNKNOWN ist, entferne iterativ das letzte Wort
      und versuche es erneut.
    - Wenn alle Versuche scheitern, gib einen leeren String zurück und
      logge eine Warnung auf der Konsole.
    """

    base_name, phenotype_tags = sanitize_for_matching(name)
    tokens = base_name.split()
    attempted: List[str] = []

    amr = importr("AMR")

    while tokens:
        candidate = " ".join(tokens)
        attempted.append(candidate)
        mos = amr.as_mo(StrVector([candidate]))
        code = r["as.character"](mos)[0]
        if code not in ("NA", "NULL", "UNKNOWN"):
            if candidate != name:
                print(
                    f"[WARN] Resolved '{name}' via shortened name "
                    f"'{candidate}' → {code}"
                )
            return code
        # Kein Treffer, versuche es mit einem kürzeren Namen
        print(
            f"[WARN] Could not resolve species name '{candidate}' "
            f"(got '{code}'), trying shorter variant..."
        )
        tokens = tokens[:-1]

    print(
        "[WARN] Failed to resolve AMR mo for species "
        f"'{name}' after trying: {', '.join(attempted)}"
    )
    return "", phenotype_tags


def resolve_amr_mo(species_names: List[str]) -> List[str]:
    """Resolve a list of species names to AMR mo codes using AMR::as_mo.

    Nutzt resolve_single_amr_mo() für jede Species, damit wir
    bei problematischen Namen schrittweise Suffixe abschneiden
    können (z. B. „EUCAST“, „SC EUCAST“, Beta-Laktamase-Angaben).
    """

    codes_with_tags = [resolve_single_amr_mo(name) for name in species_names]
    return [code for code, _ in codes_with_tags], [tags for _, tags in codes_with_tags]


def derive_phenotypes(rows: List[Dict[str, str]]) -> None:
    """Populate the 'phenotype' field based on name differences per mo code.

    Für jede Gruppe mit gleichem `amr_mo`:
    - Wähle den kürzesten Namen als Basis (z. B. „Staphylococcus aureus“).
    - Für alle Namen, die mit dieser Basis beginnen, wird der Rest
      (Suffix) als Phänotyp verwendet, z. B. „MRSA“, „MSSA“,
      „beta-lactamase positive“ usw.
    - Andernfalls wird der komplette Name als Phänotyp verwendet
      (sollte selten vorkommen, macht die Heuristik aber robust).
    """

    by_mo: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_mo[row["amr_mo"]].append(row)

    for mo, group in by_mo.items():
        names = [g["species_name"] for g in group]
        base = min(names, key=len)
        base_clean = sanitize_for_matching(base)[0]
        for row in group:
            name = row["species_name"]
            phenotype = " ".join(row.get("phenotype_tags", []))
            working = sanitize_for_matching(name)[0]
            if working.startswith(base_clean):
                suffix = working[len(base_clean) :].strip()
                extra = suffix.strip(" ,()") if suffix else ""
                if phenotype and extra:
                    phenotype = f"{phenotype} {extra}".strip()
                elif not phenotype:
                    phenotype = extra
            else:
                if not phenotype:
                    phenotype = working
            row["phenotype"] = phenotype.strip()


def write_mapped_species(path: Path, rows: List[Dict[str, str]]) -> None:
    fieldnames = ["species_id", "species_name", "amr_mo", "phenotype"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            row.pop("phenotype_tags", None)
            writer.writerow(
                {
                    "species_id": row["species_id"],
                    "species_name": row["species_name"],
                    "amr_mo": row.get("amr_mo", ""),
                    "phenotype": row.get("phenotype", ""),
                }
            )


def main() -> None:
    html_text = load_html()
    species = extract_species(html_text)

    # 1) Roh-Liste speichern
    write_raw_species(OUTPUT_DIR / "species_eucast_raw.csv", species)

    # 2) AMR-codes in einem Rutsch auflösen
    species_ids = [sid for sid, _ in species]
    species_names = [name for _, name in species]
    amr_codes, phenotype_tags = resolve_amr_mo(species_names)

    mapped_rows: List[Dict[str, str]] = []
    for sid, name, mo, tags in zip(species_ids, species_names, amr_codes, phenotype_tags):
        mapped_rows.append(
            {
                "species_id": sid,
                "species_name": name,
                "amr_mo": mo,
                "phenotype": "",
                "phenotype_tags": tags,
            }
        )

    derive_phenotypes(mapped_rows)
    write_mapped_species(OUTPUT_DIR / "species_eucast_with_amr.csv", mapped_rows)


if __name__ == "__main__":
    main()
