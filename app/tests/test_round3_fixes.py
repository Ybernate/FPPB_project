"""Tests for the round-3 fixes (master-prompt audit): molecule name search, process
performance/robustness, deterministic cache keys, organism classification, translation
quality, and the interactive network. Network-touching tests carry the ``network`` mark.
"""

from __future__ import annotations

import pytest

from app.core import reactome_client, chembl_client, data_loader
from app.components import charts


# ---------------------------------------------------------------------------
# 3.4 / 3.5 Translation quality — no word-by-word garbage, English fallback
# ---------------------------------------------------------------------------
class TestPathwayTranslation:
    def test_cellular_response_to_hypoxia_is_correct(self):
        assert reactome_client.translate_pathway_name("Cellular response to hypoxia") == (
            "Respuesta celular a la hipoxia"
        )

    def test_known_full_names(self):
        assert reactome_client.translate_pathway_name("Apoptosis") == "Apoptosis"
        assert reactome_client.translate_pathway_name("DNA Repair") == "Reparación del ADN"
        assert reactome_client.translate_pathway_name("Metabolism of lipids") == "Metabolismo de lípidos"

    def test_untranslatable_keeps_english_not_garbage(self):
        """No mixed-language / word-by-word output: unknown names stay in English."""
        name = "RHOA GTPase cycle"
        out = reactome_client.translate_pathway_name(name)
        assert out == name  # unchanged English, never 'ciclo GTPase de RHOA' garbage

    def test_glossary_returns_none_when_not_confident(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(reactome_client.__file__).resolve().parents[2] / "scripts"))
        from pathways_es_glossary import translate_curated

        assert translate_curated("Some unknown pathway XYZ") is None
        assert translate_curated("Apoptosis") == "Apoptosis"


# ---------------------------------------------------------------------------
# 2.1 Deterministic cache key (SHA-256, not Python hash())
# ---------------------------------------------------------------------------
class TestDeterministicCacheKey:
    def test_enrichment_key_is_stable_across_calls(self, monkeypatch):
        """The persistent cache key for the same UniProt set must be identical every run."""
        captured = []

        def fake_get(cache_key, db_path=None):
            captured.append(cache_key)
            return {"pathways": [], "token": None, "not_found_count": 0, "total_targets": 2}

        monkeypatch.setattr(reactome_client, "_get_from_cache", fake_get)
        ids = ["P35354", "P00915"]
        reactome_client.get_pathway_enrichment(ids, page_size=15)
        reactome_client.get_pathway_enrichment(list(reversed(ids)), page_size=15)
        assert len(captured) == 2
        assert captured[0] == captured[1], "Same UniProt set must yield the same cache key"
        assert "reactome:enrichment:" in captured[0]
        # SHA-256 hex fragment (deterministic), not a Python hash int.
        frag = captured[0].split(":")[2]
        assert len(frag) == 32 and all(c in "0123456789abcdef" for c in frag)


# ---------------------------------------------------------------------------
# 3.6 Molecule search finds well-known compounds via ChEMBL (not only local index)
# ---------------------------------------------------------------------------
class TestMoleculeNameSearch:
    def test_name_variants_maps_spanish(self):
        from app.components.tab_molecule import _name_variants

        assert "caffeine" in _name_variants("cafeina")
        assert "quercetin" in _name_variants("Quercetina")
        # Raw query always included as fallback.
        assert "vanillin" in _name_variants("vanillin")

    @pytest.mark.network
    @pytest.mark.parametrize(
        "query",
        ["Cafeína", "Quercetina", "Vainillina", "Artemisinina", "Penicilina", "Tetrodotoxina"],
    )
    def test_six_compounds_resolve(self, query):
        from app.components.tab_molecule import _resolve_molecule_entity, detect_molecule_format

        dt, _ = detect_molecule_format(query)
        entity = _resolve_molecule_entity(query, dt)
        assert entity is not None and entity.get("chembl_id"), f"'{query}' should resolve via ChEMBL"


# ---------------------------------------------------------------------------
# 3.8 / 3.9 Organism classification — only is_plant=1 returned as source plants
# ---------------------------------------------------------------------------
class TestOrganismClassification:
    def test_get_compound_plants_filters_is_plant(self):
        import sqlite3

        conn = data_loader.get_connection()
        # Confirm the query restricts to plants (no non-plant organisms leak).
        rows = data_loader.get_compound_plants("VFLDPWHFBUODDF")
        for r in rows:
            oid = conn.execute(
                "SELECT is_plant FROM organisms WHERE canonical_name = ?",
                (r["canonical_name"],),
            ).fetchone()
            assert oid and oid[0] == 1, f"Non-plant organism leaked: {r['canonical_name']}"

    def test_bulk_plants_filters_is_plant(self):
        res = data_loader.get_plants_for_blocks(["VFLDPWHFBUODDF"])
        conn = data_loader.get_connection()
        for plants in res.values():
            for p in plants:
                row = conn.execute(
                    "SELECT is_plant FROM organisms WHERE canonical_name = ?",
                    (p["canonical_name"],),
                ).fetchone()
                assert row and row[0] == 1


# ---------------------------------------------------------------------------
# 3.1 / 3.2 Process crossing is bounded, concurrent and resilient
# ---------------------------------------------------------------------------
class TestProcessPerformanceContract:
    def test_get_compounds_for_targets_caps_breadth(self, monkeypatch):
        """Never fans out to more than max_targets per search (prevents the hang)."""
        calls = []

        def fake_single(tid, **kwargs):
            calls.append(tid)
            return [{"chembl_mol": "CHEMBLX", "pchembl": 6.5, "standard_relation": "=",
                     "standard_type": "IC50", "valor_nM": 100.0, "target_chembl_id": tid}]

        monkeypatch.setattr(chembl_client, "get_compounds_for_target", fake_single)
        many = [f"CHEMBL{i}" for i in range(200)]
        out = chembl_client.get_compounds_for_targets(many, max_targets=25)
        assert len(calls) == 25, f"Expected a hard cap of 25 target fetches, got {len(calls)}"
        assert out

    def test_one_failing_target_does_not_abort(self, monkeypatch):
        """A target that raises must not invalidate the others (partial recovery)."""
        def flaky(tid, **kwargs):
            if tid == "CHEMBL2":
                raise TimeoutError("read timed out")
            return [{"chembl_mol": "M", "pchembl": 7.0, "standard_relation": "=",
                     "standard_type": "Ki", "valor_nM": 10.0, "target_chembl_id": tid}]

        monkeypatch.setattr(chembl_client, "get_compounds_for_target", flaky)
        out = chembl_client.get_compounds_for_targets(["CHEMBL1", "CHEMBL2", "CHEMBL3"], max_targets=10)
        assert len(out) == 2, "Two good targets should still return despite one failure"


# ---------------------------------------------------------------------------
# 3.3 Interactive network renders headless and is bidirectional
# ---------------------------------------------------------------------------
class TestInteractiveNetwork:
    def test_network_runs_headless(self, monkeypatch):
        import streamlit as st

        for n in ["info", "caption", "plotly_chart", "markdown", "subheader"]:
            monkeypatch.setattr(st, n, lambda *a, **k: None, raising=False)
        monkeypatch.setattr(st, "text_input", lambda *a, **k: "", raising=False)
        # selectbox returns the first option so a molecule is "selected".
        monkeypatch.setattr(st, "selectbox", lambda label, opts, **k: opts[1] if len(opts) > 1 else opts[0], raising=False)

        comps = [{"chembl_id": "CHEMBL140", "name": "curcumin"}]
        acts = [
            {"chembl_mol": "CHEMBL140", "uniprot": "P35354", "target": "PTGS2", "tipo": "IC50", "pchembl": 6.5, "standard_relation": "="},
            {"chembl_mol": "CHEMBL140", "uniprot": "P00915", "target": "CA1", "tipo": "Ki", "pchembl": 7.2, "standard_relation": "="},
        ]
        charts.render_interactive_network("Curcuma longa", comps, acts)  # must not raise


# ---------------------------------------------------------------------------
# Follow-up fixes: molecule-potency chart (no '?'), descriptions, faster process
# ---------------------------------------------------------------------------
class TestMoleculePotencyChart:
    def test_potency_chart_groups_by_molecule_not_missing_target(self, monkeypatch):
        """render_molecule_potency must work from rows WITHOUT a target name (the data
        get_compounds_for_target returns), i.e. it must not fall back to '?'."""
        import streamlit as st

        captured = {}

        def fake_plot(fig, *a, **k):
            # Collect the y-axis category labels across traces.
            labels = []
            for tr in fig.data:
                labels += list(getattr(tr, "y", []) or [])
            captured["labels"] = labels

        for n in ["info", "caption"]:
            monkeypatch.setattr(st, n, lambda *a, **k: None, raising=False)
        monkeypatch.setattr(st, "plotly_chart", fake_plot, raising=False)

        from app.components import charts
        rows = [
            {"chembl_mol": "CHEMBLA", "standard_type": "IC50", "standard_relation": "=", "pchembl": 8.1, "target": None},
            {"chembl_mol": "CHEMBLB", "standard_type": "Ki", "standard_relation": ">", "pchembl": 6.3, "target": None},
        ]
        charts.render_molecule_potency(rows, mol_names={"CHEMBLA": "Mol A"})
        labels = captured.get("labels", [])
        assert any("Mol A" in str(l) or "CHEMBLA" in str(l) for l in labels)
        assert "?" not in labels, "Molecule potency must not label points as '?'"


class TestDescriptions:
    def test_describe_target_known_and_unknown(self):
        from app.core import descriptions

        assert "COX-2" in descriptions.describe_target("PTGS2") or "prostaglandin" in descriptions.describe_target("PTGS2").lower()
        # Unknown target: honest, no invented function.
        out = descriptions.describe_target("CHEMBLZZZ", "Some Kinase", "SINGLE PROTEIN")
        assert "no disponible" in out.lower()

    def test_describe_process_known(self):
        from app.core import descriptions

        assert descriptions.describe_process("Apoptosis")
        assert descriptions.describe_process("Cellular response to hypoxia")
        assert descriptions.describe_process("Totally unknown process") == ""


class TestFasterProcessCaps:
    def test_multi_target_crossing_caps_at_15(self, monkeypatch):
        calls = []

        def fake_single(tid, **kwargs):
            calls.append(tid)
            return []

        monkeypatch.setattr(chembl_client, "get_compounds_for_target", fake_single)
        many = [f"CHEMBL{i}" for i in range(100)]
        chembl_client.get_compounds_for_targets(many)  # default max_targets now 15
        assert len(calls) == 15
