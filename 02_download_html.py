#!/usr/bin/env python3
"""Download all EUCAST MIC HTML pages with a fixed throttle."""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path
from typing import Dict, List, Tuple

import requests

BASE_URL = (
    "https://mic.eucast.org/search/"
    "?search[method]=mic&search[antibiotic]=-1&search[species]={species}"
    "&search[disk_content]=-1&search[limit]=1000"
)

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
SPECIES_CSV = SCRIPT_DIR / "species_eucast_with_amr.csv"
OUTPUT_DIR = SCRIPT_DIR / "eucast_mic_html"
LOG_FILE = SCRIPT_DIR / "eucast_mic_download.log"
DELAY_SECONDS = 0.5


def load_species(csv_path: Path) -> List[Dict[str, str]]:
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows: List[Dict[str, str]] = []
        for row in reader:
            rows.append(
                {
                    "species_id": row["species_id"].strip(),
                    "species_name": row["species_name"].strip(),
                }
            )
    return rows


def slugify(name: str) -> str:
    import re

    slug = re.sub(r"[^A-Za-z0-9]+", "_", name.strip().lower())
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "species"


def download_species_html(
    session: requests.Session,
    species_id: str,
    species_name: str,
    output_dir: Path,
) -> Path:
    url = BASE_URL.format(species=species_id)
    response = session.get(url, timeout=60)
    response.raise_for_status()
    filename = f"{species_id}_{slugify(species_name)}.html"
    destination = output_dir / filename
    destination.write_bytes(response.content)
    return destination


def main() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    species_rows = load_species(SPECIES_CSV)
    if not species_rows:
        logging.error("No species entries found in %s", SPECIES_CSV)
        raise SystemExit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()

    logging.info(
        "Starting EUCAST MIC download for %d species (output: %s)",
        len(species_rows),
        OUTPUT_DIR,
    )

    successes = 0
    failures: List[Tuple[str, str, str]] = []

    for index, row in enumerate(species_rows, start=1):
        species_id = row["species_id"]
        species_name = row["species_name"]
        filename = f"{species_id}_{slugify(species_name)}.html"
        destination = OUTPUT_DIR / filename

        if destination.exists():
            logging.info(
                "[%d/%d] Skipping %s (%s) – already downloaded",
                index,
                len(species_rows),
                species_name,
                species_id,
            )
            successes += 1
            continue

        logging.info(
            "[%d/%d] Fetching species %s (%s) after %.2fs delay",
            index,
            len(species_rows),
            species_name,
            species_id,
            DELAY_SECONDS,
        )
        time.sleep(DELAY_SECONDS)

        try:
            destination = download_species_html(
                session, species_id, species_name, OUTPUT_DIR
            )
        except Exception as exc:  # noqa: BLE001
            logging.exception(
                "Failed to download species %s (%s): %s",
                species_name,
                species_id,
                exc,
            )
            failures.append((species_id, species_name, str(exc)))
            continue

        successes += 1
        logging.info(
            "Downloaded species %s (%s) to %s",
            species_name,
            species_id,
            destination,
        )

    logging.info("Download finished: %d succeeded, %d failed", successes, len(failures))
    if failures:
        for entry in failures:
            logging.warning("Failed: %s", entry)


if __name__ == "__main__":
    main()
