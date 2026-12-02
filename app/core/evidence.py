"""Unified evidence-provenance model (reviewer section 5).

Every relationship the app displays must be traceable to its origin, and different
kinds of evidence must not be shown as if they were equivalent. This module provides a
single internal vocabulary used across the tabs:

- ``EntityKind`` / ``RelationKind``: the conceptual data model (plant, molecule,
  measurement, target, pathway, and the relationships between them).
- ``EvidenceCategory``: how strong/what kind a relationship is — a reported occurrence
  is not the same as a measured bioactivity, which is not the same as statistical
  pathway enrichment, which is not the same as a *derived multi-step* link.
- ``SOURCE_URLS`` / ``source_url(...)``: deep links to the originating record (LOTUS,
  COCONUT, ChEMBL, Reactome, GBIF, UniProt) so a user can verify any claim.
- ``build_legend()``: the data behind the on-screen legend that makes the evidence
  categories explicit to every reader.

The most important rule it encodes (reviewer 5B): a plant is **not** shown as directly
acting on a pathway. The plant→pathway link is a DERIVED chain
(plant → metabolite → measured protein → pathway participant), and it is labelled as
such, never as a measured or curated fact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class EntityKind(str, Enum):
    PLANT = "plant"
    OCCURRENCE = "occurrence"
    MOLECULE = "molecule"
    MEASUREMENT = "measurement"
    TARGET = "target"
    PATHWAY = "pathway"


class RelationKind(str, Enum):
    PLANT_CONTAINS_MOLECULE = "plant_contains_molecule"
    MOLECULE_HAS_MEASUREMENT = "molecule_has_measurement"
    MOLECULE_ACTS_ON_TARGET = "molecule_acts_on_target"
    TARGET_IN_PATHWAY = "target_in_pathway"
    PATHWAY_ENRICHED = "pathway_enriched"
    PLANT_LINKED_TO_PATHWAY = "plant_linked_to_pathway"  # DERIVED, multi-step


class EvidenceCategory(str, Enum):
    """How a relationship is supported. These are NOT equivalent forms of evidence."""

    REPORTED_OCCURRENCE = "reported_occurrence"      # LOTUS/COCONUT literature report
    MEASURED_BIOACTIVITY = "measured_bioactivity"    # ChEMBL quantitative assay
    PATHWAY_MEMBERSHIP = "pathway_membership"        # Reactome curation
    STATISTICAL_ENRICHMENT = "statistical_enrichment"  # Reactome ORA (FDR)
    DERIVED_MULTISTEP = "derived_multistep"          # inferred chain across sources
    TAXONOMIC_RESOLUTION = "taxonomic_resolution"    # GBIF name resolution


# Which source backs each relationship type (reviewer 5B table).
RELATION_SOURCE: dict[RelationKind, tuple[str, EvidenceCategory]] = {
    RelationKind.PLANT_CONTAINS_MOLECULE: ("LOTUS / COCONUT", EvidenceCategory.REPORTED_OCCURRENCE),
    RelationKind.MOLECULE_HAS_MEASUREMENT: ("ChEMBL", EvidenceCategory.MEASURED_BIOACTIVITY),
    RelationKind.MOLECULE_ACTS_ON_TARGET: ("ChEMBL", EvidenceCategory.MEASURED_BIOACTIVITY),
    RelationKind.TARGET_IN_PATHWAY: ("Reactome", EvidenceCategory.PATHWAY_MEMBERSHIP),
    RelationKind.PATHWAY_ENRICHED: ("Reactome", EvidenceCategory.STATISTICAL_ENRICHMENT),
    RelationKind.PLANT_LINKED_TO_PATHWAY: (
        "LOTUS/COCONUT → ChEMBL → Reactome",
        EvidenceCategory.DERIVED_MULTISTEP,
    ),
}


# Human-facing labels (Spanish) and a one-line plain-language meaning per category.
CATEGORY_LABELS: dict[EvidenceCategory, dict[str, str]] = {
    EvidenceCategory.REPORTED_OCCURRENCE: {
        "icon": "🌿",
        "label": "Ocurrencia reportada",
        "meaning": "La literatura reporta que la planta contiene la molécula (LOTUS/COCONUT). "
        "No indica cuánta hay.",
    },
    EvidenceCategory.MEASURED_BIOACTIVITY: {
        "icon": "🎯",
        "label": "Bioactividad medida",
        "meaning": "Ensayo cuantitativo (IC50/Ki) de la molécula sobre una proteína humana (ChEMBL).",
    },
    EvidenceCategory.PATHWAY_MEMBERSHIP: {
        "icon": "🧩",
        "label": "Pertenencia a ruta",
        "meaning": "La proteína participa en la ruta según la curación de Reactome.",
    },
    EvidenceCategory.STATISTICAL_ENRICHMENT: {
        "icon": "📊",
        "label": "Enriquecimiento estadístico",
        "meaning": "La ruta está sobre-representada entre las proteínas medidas (FDR). "
        "No demuestra activación, inhibición ni eficacia.",
    },
    EvidenceCategory.DERIVED_MULTISTEP: {
        "icon": "🔗",
        "label": "Relación derivada (varios pasos)",
        "meaning": "Cadena inferida planta → metabolito → proteína medida → ruta. "
        "No es una medición directa de la planta sobre la ruta.",
    },
    EvidenceCategory.TAXONOMIC_RESOLUTION: {
        "icon": "🧬",
        "label": "Resolución taxonómica",
        "meaning": "Nombre aceptado y sinónimos resueltos vía GBIF.",
    },
}


# Deep-link templates to the originating record for verification (reviewer 5B).
SOURCE_URLS: dict[str, str] = {
    "chembl_molecule": "https://www.ebi.ac.uk/chembl/compound_report_card/{id}/",
    "chembl_target": "https://www.ebi.ac.uk/chembl/target_report_card/{id}/",
    "chembl_assay": "https://www.ebi.ac.uk/chembl/assay_report_card/{id}/",
    "chembl_document": "https://www.ebi.ac.uk/chembl/document_report_card/{id}/",
    "uniprot": "https://www.uniprot.org/uniprotkb/{id}",
    "reactome": "https://reactome.org/content/detail/{id}",
    "gbif": "https://www.gbif.org/species/{id}",
    "doi": "https://doi.org/{id}",
}


def source_url(kind: str, identifier: Optional[str]) -> Optional[str]:
    """Builds a verification URL for an identifier, or None when it cannot be linked."""
    if not identifier:
        return None
    tmpl = SOURCE_URLS.get(kind)
    if not tmpl:
        return None
    return tmpl.format(id=str(identifier).strip())


@dataclass
class Provenance:
    """Attribution attached to any displayed relationship."""

    relation: RelationKind
    source: str
    category: EvidenceCategory
    url: Optional[str] = None
    detail: Optional[str] = None

    @classmethod
    def for_relation(
        cls, relation: RelationKind, url: Optional[str] = None, detail: Optional[str] = None
    ) -> "Provenance":
        source, category = RELATION_SOURCE[relation]
        return cls(relation=relation, source=source, category=category, url=url, detail=detail)

    def badge(self) -> str:
        meta = CATEGORY_LABELS[self.category]
        return f"{meta['icon']} {meta['label']} · {self.source}"


def build_legend(categories: Optional[list[EvidenceCategory]] = None) -> list[dict[str, str]]:
    """Returns legend rows (icon, label, meaning) for the on-screen evidence legend.

    When ``categories`` is given, only those are returned (so a tab shows only the
    evidence types actually present on screen).
    """
    cats = categories or list(CATEGORY_LABELS.keys())
    out: list[dict[str, str]] = []
    for cat in cats:
        meta = CATEGORY_LABELS[cat]
        out.append({"icon": meta["icon"], "label": meta["label"], "meaning": meta["meaning"]})
    return out
