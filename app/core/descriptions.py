"""Plain-language explanations for proteins, pathways and molecules (user feedback).

The app should be understandable by anyone, so each protein/pathway/molecule gets a
short, honest description of what it is or does. Descriptions come from:
  * a small curated glossary of very common human targets and processes (reviewed), and
  * live sources (ChEMBL target type, Reactome summation) when available, cached.
When nothing reliable is known, we say so rather than invent a function.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from typing import Optional

logger = logging.getLogger(__name__)

REACTOME_CONTENT_URL = "https://reactome.org/ContentService"
_UA = "FitoEvidencia/1.0 (academic)"

# Curated one-line functions for frequently seen human targets (gene symbol / UniProt).
# Kept short and non-clinical; reviewed by hand. Extend as needed.
TARGET_FUNCTIONS: dict[str, str] = {
    "PTGS2": "Enzima (COX-2) que produce prostaglandinas; participa en la inflamación.",
    "P35354": "Enzima (COX-2) que produce prostaglandinas; participa en la inflamación.",
    "PTGS1": "Enzima (COX-1) que produce prostaglandinas de mantenimiento (p. ej. protección gástrica).",
    "EGFR": "Receptor de superficie que controla el crecimiento y división de las células.",
    "ESR1": "Receptor de estrógenos; regula la expresión de genes en respuesta a hormonas.",
    "TNF": "Proteína señalizadora central en la respuesta inflamatoria e inmunitaria.",
    "ACHE": "Enzima que degrada el neurotransmisor acetilcolina en las sinapsis.",
    "NOS2": "Enzima que produce óxido nítrico; implicada en respuestas inmunitarias.",
    "TP53": "Proteína supresora de tumores que regula el ciclo celular y la apoptosis.",
    "CA2": "Anhidrasa carbónica II: interconvierte CO2 y bicarbonato; equilibrio ácido-base.",
    "P00918": "Anhidrasa carbónica II: interconvierte CO2 y bicarbonato; equilibrio ácido-base.",
    "P00915": "Anhidrasa carbónica I: interconvierte CO2 y bicarbonato.",
    "BACE1": "Enzima que corta la proteína precursora amiloide (estudiada en Alzheimer).",
    "MAOB": "Enzima que degrada neurotransmisores como la dopamina.",
    "HDAC1": "Enzima que modifica histonas y regula qué genes se expresan.",
}

# Curated descriptions for common biological processes (English pathway stems).
PROCESS_FUNCTIONS: dict[str, str] = {
    "apoptosis": "Muerte celular programada: proceso ordenado por el cual una célula se autodestruye.",
    "inflammation": "Respuesta de defensa del organismo ante daño o infección.",
    "cell cycle": "Secuencia de etapas por las que una célula crece y se divide.",
    "dna repair": "Mecanismos que corrigen daños en el ADN.",
    "metabolism": "Conjunto de reacciones químicas que producen y consumen energía y moléculas.",
    "hypoxia": "Respuesta de la célula a la falta de oxígeno.",
    "oxidative stress": "Desequilibrio entre radicales libres y defensas antioxidantes.",
    "immune system": "Sistema que defiende al organismo de agentes externos.",
    "autophagy": "Proceso de reciclaje interno de componentes celulares.",
    "signal transduction": "Cómo las células reciben y responden a señales externas.",
}


def describe_target(gene_or_uniprot: str, pref_name: str = "", target_type: str = "") -> str:
    """Returns a short plain-language description of a protein target.

    Prefers the curated glossary; otherwise states the ChEMBL target type/name honestly
    without inventing a biological function.
    """
    key = (gene_or_uniprot or "").strip().upper()
    if key in TARGET_FUNCTIONS:
        return TARGET_FUNCTIONS[key]
    if pref_name:
        tt = f" ({target_type.lower()})" if target_type else ""
        return f"Proteína humana: {pref_name}{tt}. Función detallada no disponible en el glosario local."
    return "Proteína humana individual. Función detallada no disponible en el glosario local."


def describe_process(name_en: str) -> str:
    """Returns a short plain-language description of a biological process by English name."""
    low = (name_en or "").strip().lower()
    for stem, desc in PROCESS_FUNCTIONS.items():
        if stem in low:
            return desc
    return ""


def describe_pathway(st_id: str, timeout: float = 8.0) -> Optional[str]:
    """Fetches Reactome's short summary (summation) for a pathway, or None.

    Used to explain a pathway in the UI. Network-bound and cached by the caller.
    """
    sid = (st_id or "").strip()
    if not sid:
        return None
    url = f"{REACTOME_CONTENT_URL}/data/query/{sid}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
        summ = data.get("summation") or []
        if summ and isinstance(summ, list):
            text = summ[0].get("text") or ""
            # Strip any HTML and trim to a short teaser.
            import re as _re

            text = _re.sub(r"<[^>]+>", "", text)
            text = _re.sub(r"\s+", " ", text).strip()
            if text:
                return text[:280] + ("…" if len(text) > 280 else "")
    except Exception as e:  # pragma: no cover - network dependent
        logger.debug("describe_pathway failed for %s: %s", sid, e)
    return None
