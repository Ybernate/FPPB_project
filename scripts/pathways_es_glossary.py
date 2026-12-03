"""Curated Spanish scientific names for Reactome pathways (shared glossary).

Design (user feedback 3.4): no word-by-word machine translation. We only emit a
Spanish name when a confident, grammatically-correct scientific translation exists —
either an exact curated full name or a safe regex pattern. Otherwise ``translate_curated``
returns ``None`` and the UI shows the official English name.

Gene symbols, protein names, molecule names and Reactome IDs are never translated.
"""

from __future__ import annotations

import re
from typing import Optional

# Exact, validated full-name translations (lowercased key -> Spanish).
CURATED_FULL: dict[str, str] = {
    "apoptosis": "Apoptosis",
    "programmed cell death": "Muerte celular programada",
    "intrinsic pathway for apoptosis": "Vía intrínseca de la apoptosis",
    "cell cycle": "Ciclo celular",
    "cell cycle, mitotic": "Ciclo celular mitótico",
    "mitotic g1 phase and g1/s transition": "Fase G1 mitótica y transición G1/S",
    "dna repair": "Reparación del ADN",
    "dna replication": "Replicación del ADN",
    "metabolism": "Metabolismo",
    "metabolism of lipids": "Metabolismo de lípidos",
    "metabolism of proteins": "Metabolismo de proteínas",
    "metabolism of carbohydrates": "Metabolismo de carbohidratos",
    "metabolism of amino acids and derivatives": "Metabolismo de aminoácidos y derivados",
    "metabolism of rna": "Metabolismo del ARN",
    "immune system": "Sistema inmunitario",
    "innate immune system": "Sistema inmunitario innato",
    "adaptive immune system": "Sistema inmunitario adaptativo",
    "cytokine signaling in immune system": "Señalización de citocinas en el sistema inmunitario",
    "signal transduction": "Transducción de señales",
    "gene expression": "Expresión génica",
    "gene expression (transcription)": "Expresión génica (transcripción)",
    "hemostasis": "Hemostasia",
    "cellular responses to stress": "Respuestas celulares al estrés",
    "cellular responses to stimuli": "Respuestas celulares a estímulos",
    "cellular response to hypoxia": "Respuesta celular a la hipoxia",
    "cellular senescence": "Senescencia celular",
    "oxidative stress induced senescence": "Senescencia inducida por estrés oxidativo",
    "autophagy": "Autofagia",
    "macroautophagy": "Macroautofagia",
    "inflammasomes": "Inflamasomas",
    "toll-like receptor cascades": "Cascadas de receptores tipo Toll",
    "neutrophil degranulation": "Desgranulación de neutrófilos",
    "extracellular matrix organization": "Organización de la matriz extracelular",
    "transmembrane transport of small molecules": "Transporte transmembrana de moléculas pequeñas",
    "transport of small molecules": "Transporte de moléculas pequeñas",
    "vesicle-mediated transport": "Transporte mediado por vesículas",
    "membrane trafficking": "Tráfico de membrana",
    "reversible hydration of carbon dioxide": "Hidratación reversible del dióxido de carbono",
    "biological oxidations": "Oxidaciones biológicas",
    "fatty acid metabolism": "Metabolismo de ácidos grasos",
    "cholesterol biosynthesis": "Biosíntesis de colesterol",
    "glycolysis": "Glucólisis",
    "gluconeogenesis": "Gluconeogénesis",
    "citric acid cycle (tca cycle)": "Ciclo del ácido cítrico (ciclo de Krebs)",
    "the citric acid (tca) cycle and respiratory electron transport":
        "Ciclo del ácido cítrico (Krebs) y transporte de electrones respiratorio",
    "g alpha (i) signalling events": "Eventos de señalización de G alfa (i)",
    "gpcr downstream signalling": "Señalización descendente de GPCR",
    "gpcr ligand binding": "Unión de ligandos a GPCR",
    "signaling by interleukins": "Señalización por interleucinas",
    "signaling by receptor tyrosine kinases": "Señalización por receptores tirosina quinasa",
    "signaling by nuclear receptors": "Señalización por receptores nucleares",
    "post-translational protein modification": "Modificación postraduccional de proteínas",
    "transcriptional regulation by tp53": "Regulación transcripcional por TP53",
    "diseases of signal transduction": "Enfermedades de la transducción de señales",
    "developmental biology": "Biología del desarrollo",
    "neuronal system": "Sistema neuronal",
    "muscle contraction": "Contracción muscular",
}

# Safe pattern translations (regex, case-insensitive). Only grammatically sound,
# unambiguous constructions. $PROTEIN/token captures keep gene symbols untouched.
CURATED_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^cellular response to (.+)$", re.I), r"Respuesta celular a \1"),
    (re.compile(r"^cellular responses to (.+)$", re.I), r"Respuestas celulares a \1"),
    (re.compile(r"^metabolism of (.+)$", re.I), r"Metabolismo de \1"),
    (re.compile(r"^biosynthesis of (.+)$", re.I), r"Biosíntesis de \1"),
    (re.compile(r"^transport of (.+)$", re.I), r"Transporte de \1"),
    (re.compile(r"^regulation of (.+)$", re.I), r"Regulación de \1"),
    (re.compile(r"^degradation of (.+)$", re.I), r"Degradación de \1"),
    (re.compile(r"^signaling by (.+)$", re.I), r"Señalización por \1"),
    (re.compile(r"^activation of (.+)$", re.I), r"Activación de \1"),
]

# A few noun translations used only to finish pattern tails (kept minimal and safe).
_TAIL_TERMS: dict[str, str] = {
    "hypoxia": "la hipoxia",
    "oxidative stress": "el estrés oxidativo",
    "lipids": "lípidos",
    "proteins": "proteínas",
    "carbohydrates": "carbohidratos",
    "amino acids": "aminoácidos",
    "nucleotides": "nucleótidos",
    "glucose": "glucosa",
}


def translate_curated(name: str) -> Optional[str]:
    """Returns a confident Spanish name, or None when English should be kept.

    Never does lossy word-by-word translation: either a validated full match, a safe
    pattern with a known tail term, else None.
    """
    if not name:
        return None
    key = name.strip().lower()

    if key in CURATED_FULL:
        return CURATED_FULL[key]

    for pat, template in CURATED_PATTERNS:
        m = pat.match(name.strip())
        if not m:
            continue
        tail = m.group(1).strip()
        tail_es = _TAIL_TERMS.get(tail.lower())
        if tail_es is None:
            # Only translate the tail when we have a validated term; otherwise skip so
            # we never emit a half-English, half-Spanish name.
            continue
        # template holds a literal "\1" placeholder for the tail.
        return template.replace(r"\1", tail_es)

    return None
