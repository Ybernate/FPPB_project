#!/usr/bin/env python3
"""Build data/pathways_es.json from Reactome's human pathway list.

Downloads Reactome's ReactomePathways.txt, filters to Homo sapiens rows, and
writes a JSON map  stId -> {"en": <name>, "es": <name|null>}.

TRANSLATION POLICY (fixed after user feedback 3.4):
We do NOT call any external translation service at build time, and we do NOT do
lossy word-by-word translation (that produced grammatical garbage such as
"celular respuesra a hypoxia"). Instead:
  * A curated dictionary of validated full/partial Spanish scientific names is
    applied (phrase-level, longest match first).
  * When NO confident translation is available, "es" is set to null, and the UI
    shows the official English name as-is (per instruction: show English before a
    wrong translation). Gene symbols, molecules and Reactome IDs are never altered.

The script is resilient: if the download fails it prints an error and exits 1 —
it never fabricates pathway data.

Usage:
    python scripts/build_pathways_es.py [--limit N]
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

REACTOME_URL = "https://reactome.org/download/current/ReactomePathways.txt"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_PATH = PROJECT_ROOT / "data" / "pathways_es.json"
HUMAN_SPECIES = "Homo sapiens"

# The curated glossary lives next to this script and is shared with the app.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pathways_es_glossary import translate_curated  # noqa: E402


def download_reactome(url: str) -> str:
    """Downloads the Reactome pathways TSV. Raises on failure (no fabrication)."""
    req = urllib.request.Request(url, headers={"User-Agent": "FitoEvidencia-build/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return data.decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build data/pathways_es.json from Reactome (human pathways).")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit to the first N human pathways (default: all).",
    )
    args = parser.parse_args()

    print(f"[*] Downloading Reactome pathways from {REACTOME_URL} ...")
    try:
        text = download_reactome(REACTOME_URL)
    except Exception as exc:  # network error, HTTP error, timeout, etc.
        print(f"ERROR: no se pudo descargar ReactomePathways.txt desde {REACTOME_URL}: {exc}", file=sys.stderr)
        return 1

    mapping: dict[str, dict] = {}
    total_rows = 0
    translated_count = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        st_id, name, species = parts[0].strip(), parts[1].strip(), parts[2].strip()
        total_rows += 1
        if species != HUMAN_SPECIES:
            continue
        if st_id in mapping:
            continue
        es = translate_curated(name)  # None when no confident translation
        if es:
            translated_count += 1
        mapping[st_id] = {"en": name, "es": es}
        if args.limit is not None and len(mapping) >= args.limit:
            break

    if not mapping:
        print(
            "ERROR: no se encontraron filas de Homo sapiens en el archivo descargado; "
            "no se escribirá nada (no se fabrican datos).",
            file=sys.stderr,
        )
        return 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2, sort_keys=True)

    print(f"[*] Scanned {total_rows:,} Reactome rows.")
    print(f"[SUCCESS] Wrote {len(mapping):,} human pathway entries to {OUTPUT_PATH}")
    print(f"[*] {translated_count:,} have a curated Spanish name; the rest fall back to English in the UI.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
