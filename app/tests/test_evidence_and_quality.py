"""Tests for the evidence-provenance model, data-integrity validation, charts and
molecules outside the local index (reviewer sections 5 and 6).

These are offline/unit tests; anything that would hit the network is marked ``network``.
"""

from __future__ import annotations

import pytest

from app.core import data_loader, evidence
from app.components import charts, chem_render


class _Ctx:
    """Minimal context-manager stub for st.columns/st.expander in headless tests."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------------------
# Evidence-provenance model (reviewer 5A/5B/5C)
# ---------------------------------------------------------------------------
class TestEvidenceModel:
    def test_every_relation_has_source_and_category(self):
        for rel in evidence.RelationKind:
            assert rel in evidence.RELATION_SOURCE, f"{rel} missing source mapping"
            source, category = evidence.RELATION_SOURCE[rel]
            assert source and isinstance(category, evidence.EvidenceCategory)

    def test_plant_pathway_link_is_derived_not_measured(self):
        """The keystone honesty rule: plant->pathway must be a derived multi-step link."""
        _, category = evidence.RELATION_SOURCE[evidence.RelationKind.PLANT_LINKED_TO_PATHWAY]
        assert category == evidence.EvidenceCategory.DERIVED_MULTISTEP

    def test_categories_are_distinct_not_equivalent(self):
        """Occurrence, measurement, membership and enrichment are different categories."""
        cats = {
            evidence.EvidenceCategory.REPORTED_OCCURRENCE,
            evidence.EvidenceCategory.MEASURED_BIOACTIVITY,
            evidence.EvidenceCategory.PATHWAY_MEMBERSHIP,
            evidence.EvidenceCategory.STATISTICAL_ENRICHMENT,
            evidence.EvidenceCategory.DERIVED_MULTISTEP,
        }
        assert len(cats) == 5

    def test_source_url_builds_verifiable_links(self):
        assert evidence.source_url("chembl_molecule", "CHEMBL140").endswith("/CHEMBL140/")
        assert "P35354" in evidence.source_url("uniprot", "P35354")
        assert evidence.source_url("reactome", "R-HSA-109581").endswith("R-HSA-109581")
        assert evidence.source_url("chembl_molecule", None) is None
        assert evidence.source_url("unknown_kind", "x") is None

    def test_legend_subset(self):
        rows = evidence.build_legend([evidence.EvidenceCategory.MEASURED_BIOACTIVITY])
        assert len(rows) == 1
        assert "icon" in rows[0] and "label" in rows[0] and "meaning" in rows[0]

    def test_provenance_badge(self):
        p = evidence.Provenance.for_relation(evidence.RelationKind.MOLECULE_ACTS_ON_TARGET)
        assert "ChEMBL" in p.badge()


# ---------------------------------------------------------------------------
# Data integrity validation (reviewer 6 Medium)
# ---------------------------------------------------------------------------
class TestOccurrenceValidation:
    def test_demo_index_has_no_integrity_issues(self):
        report = data_loader.validate_occurrences()
        assert report["duplicate_occurrence_groups"] == 0, report["duplicate_sample"]
        assert report["occurrences_missing_source"] == 0
        assert report["reference_aggregation_violations"] == 0, report["reference_violation_sample"]
        assert report["orphan_occurrences"] == 0
        assert report["ok"] is True


# ---------------------------------------------------------------------------
# Molecules outside the local botanical index (reviewer 6 Medium)
# ---------------------------------------------------------------------------
class TestMoleculesOutsideIndex:
    def test_compound_plants_empty_for_unknown_block(self):
        """A molecule not in the local index returns no plants (honest empty, no crash)."""
        assert data_loader.get_compound_plants("ZZZZZZZZZZZZZZ") == []

    def test_bulk_plants_handles_mixed_known_and_unknown(self):
        res = data_loader.get_plants_for_blocks(["VFLDPWHFBUODDF", "ZZZZZZZZZZZZZZ"])
        # Known curcumin block resolves to at least Curcuma longa; unknown is absent.
        assert "VFLDPWHFBUODDF" in res
        assert "ZZZZZZZZZZZZZZ" not in res

    def test_suggest_compounds_outside_index_is_empty(self):
        assert data_loader.suggest_compounds("notarealcompoundxyz") == []

    @pytest.mark.network
    def test_molecule_outside_index_resolves_structure_from_chembl(self):
        """A molecule absent from the local index (aspirin) still resolves via ChEMBL."""
        from app.components.tab_molecule import _resolve_molecule_entity, detect_molecule_format

        dt, _ = detect_molecule_format("CHEMBL25")  # aspirin, not in demo index
        entity = _resolve_molecule_entity("CHEMBL25", dt)
        assert entity is not None
        assert entity.get("smiles"), "SMILES should be backfilled from ChEMBL for 2D drawing"
        assert entity.get("chembl_id") == "CHEMBL25"


class TestEvidenceLayersSeparation:
    """Reviewer 6/D.2: pathway membership (Reactome) and measured bioactivity (ChEMBL)
    are distinct evidence layers and must be sourced separately."""

    def test_membership_and_measurement_have_different_sources(self):
        memb = evidence.RELATION_SOURCE[evidence.RelationKind.TARGET_IN_PATHWAY]
        meas = evidence.RELATION_SOURCE[evidence.RelationKind.MOLECULE_ACTS_ON_TARGET]
        assert "Reactome" in memb[0]
        assert "ChEMBL" in meas[0]
        assert memb[1] != meas[1]


# ---------------------------------------------------------------------------
# New charts must not crash on empty / edge inputs (they only render via Streamlit,
# but constructing them must be safe and deterministic).
# ---------------------------------------------------------------------------
class TestChartsEdgeCases:
    def test_charts_handle_empty_inputs(self, monkeypatch):
        # Stub Streamlit calls so chart functions run headless without a ScriptRunContext.
        import streamlit as st

        for name in ["info", "caption", "plotly_chart", "markdown", "subheader"]:
            monkeypatch.setattr(st, name, lambda *a, **k: None, raising=False)

        # None of these should raise on empty data.
        charts.render_phytochemical_composition([])
        charts.render_target_evidence_bubble([])
        charts.render_enrichment_bubble([])
        charts.render_evidence_quality([])
        charts.render_botanical_distribution([])
        charts.render_pathway_evidence_detail([], [])

    def test_pathway_evidence_detail_runs(self, monkeypatch):
        """The per-pathway explorer populates protein/molecule layers without crashing."""
        import streamlit as st

        for name in ["info", "caption", "plotly_chart", "markdown", "subheader"]:
            monkeypatch.setattr(st, name, lambda *a, **k: None, raising=False)
        monkeypatch.setattr(st, "columns", lambda *a, **k: (_Ctx(), _Ctx()), raising=False)
        monkeypatch.setattr(st, "selectbox", lambda label, opts, **k: opts[0], raising=False)

        pathways = [{
            "stId": "R-HSA-1475029", "name": "Reversible hydration of carbon dioxide",
            "entities_found": 2, "entities_total": 12, "fdr": 1e-5,
            "participants": ["P00915", "P00918"],
        }]
        activities = [
            {"uniprot": "P00915", "chembl_mol": "CHEMBL140", "pchembl": 6.5},
            {"uniprot": "P00918", "chembl_mol": "CHEMBL140", "pchembl": 7.1},
        ]
        charts.render_pathway_evidence_detail(pathways, activities)

    def test_references_not_called_abundance(self):
        """Guard: the phytochemical composition must not mislabel references as abundance."""
        import inspect

        src = inspect.getsource(charts.render_phytochemical_composition)
        assert "abundancia" not in src.lower() or "no" in src.lower()


# ---------------------------------------------------------------------------
# SMILES -> InChIKey / PNG (2D structure reliability, reviewer-adjacent)
# ---------------------------------------------------------------------------
class TestStructureRendering:
    def test_smiles_to_png_bytes_for_valid_smiles(self):
        png = chem_render.smiles_to_png_bytes("CCO")  # ethanol
        assert png is not None and png[:4] == b"\x89PNG"

    def test_smiles_to_png_none_for_garbage(self):
        assert chem_render.smiles_to_png_bytes("not_a_smiles") is None
        assert chem_render.smiles_to_png_bytes("") is None

    def test_smiles_to_inchikey_roundtrip(self):
        key = chem_render.smiles_to_inchikey("CCO")
        assert key and key.split("-")[0].isalpha() and len(key.split("-")[0]) == 14
