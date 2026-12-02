"""Reusable metric cards, taxonomic confirmation, and coverage score displays.

Authoritative source:
- ORIGINAL_REQUEST.md (Requirements R1, R3, R5)
- PROJECT.md (Components: app/components/cards.py)
"""

from __future__ import annotations

from typing import Any, Optional
import streamlit as st


def render_taxonomic_confirmation_card(resolved_info: dict[str, Any]) -> None:
    """Renders the taxonomic confirmation card showing accepted name, family, vernacular names, and image."""
    st.subheader("Confirmación Taxonómica")

    accepted_name = resolved_info.get("accepted_name") or resolved_info.get("canonical_name", "Desconocido")
    scientific_name = resolved_info.get("scientific_name") or f"{accepted_name} L."
    family = resolved_info.get("family") or "No determinada"
    common_names = resolved_info.get("common_names") or []
    if not common_names:
        es = resolved_info.get("synonyms_es") or []
        en = resolved_info.get("synonyms_en") or []
        common_names = es + en
    common_names_str = ", ".join(common_names[:4]) if common_names else "No registrados"
    status = resolved_info.get("status")
    message = resolved_info.get("message")

    # Photos are intentionally not shown: the previously hard-coded iNaturalist URLs
    # could display the wrong species (review X1). If images are wanted later, fetch
    # them at runtime from GBIF occurrence media with attribution.
    st.markdown(f"**Nombre aceptado:** *{scientific_name}*")
    st.markdown(f"**Familia:** {family}")
    st.markdown(f"**Nombres comunes:** {common_names_str}")

    if status == "SYNONYM_RESOLVED" or resolved_info.get("is_synonym"):
        st.info(f"ℹ️ Sinónimo taxonómico resuelto: El nombre buscado redirige al taxón aceptado *{accepted_name}*.")
    elif status == "FUZZY_MATCH" and message:
        st.info(f"ℹ️ {message}")


def render_data_coverage_score_card(score_dict: dict[str, Any]) -> None:
    """Renders the Data Coverage Score as an interpretable evidence-coverage profile.

    Each of the five components is shown as a progress bar with its real numerator and
    denominator (so the score is interpretable, not decorative) and a plain-language
    line about which gap it reveals. When the activity analysis was capped the score is
    labelled provisional.
    """
    if not score_dict:
        return

    score_val = score_dict.get("score", 0.0)
    provisional = score_dict.get("provisional", False)

    A = score_dict.get("A", 0.0)
    B = score_dict.get("B", 0.0)
    C = score_dict.get("C", 0.0)
    D = score_dict.get("D", 0.0)
    E = score_dict.get("E", 0.0)
    total_structures = score_dict.get("total_structures", 0)
    matched_count = score_dict.get("matched_count", 0)
    targets_with_meas = score_dict.get("targets_with_measurements", 0)
    target_count = score_dict.get("target_count", 0)
    replicated = score_dict.get("replicated_target_count", 0)
    e_basis = score_dict.get("e_basis", "mediciones")
    cov = score_dict.get("analysis_coverage", {}) or {}

    st.subheader("Perfil de Cobertura de Evidencia")
    st.metric(
        label="Puntaje de Cobertura de Datos",
        value=f"{int(round(score_val))} / 100",
        delta="provisional" if provisional else None,
        delta_color="off",
    )
    st.caption(
        "¿Qué tan completa es la evidencia científica abierta de esta planta? "
        "0 = sin evidencia; 100 = caracterización muy completa. "
        "No mide eficacia ni seguridad."
    )
    if provisional:
        st.info(
            f"Puntaje **provisional**: se analizó la bioactividad de "
            f"{cov.get('analysed', 0)} de {cov.get('matched', 0)} compuestos con coincidencia "
            f"en ChEMBL (priorizados por número de referencias). Los componentes C y E son una "
            f"cota inferior; el puntaje solo puede subir al analizar el resto."
        )

    # Five components as progress bars with real numerator/denominator.
    def _bar(label: str, frac: float, detail: str, question: str) -> None:
        pct = max(0.0, min(1.0, float(frac)))
        st.markdown(f"**{label}** — {detail}")
        st.progress(pct)
        st.caption(question)

    with st.expander("📊 Desglose de los 5 componentes", expanded=True):
        st.caption(
            "Puntaje = 100 × (0.10·A + 0.20·B + 0.30·C + 0.15·D + 0.25·E). "
            "Las ponderaciones son una propuesta del autor, aún no validada."
        )
        _bar(
            "A · Compuestos reportados", A,
            f"{total_structures} estructuras en LOTUS/COCONUT (escala logarítmica hasta 100)",
            "¿Qué tanta química básica se ha reportado para esta planta?",
        )
        _bar(
            "B · Coincidencia en ChEMBL", B,
            f"{matched_count} / {total_structures} compuestos con estructura en ChEMBL (ponderado por citas)",
            "¿Cuánta de esa química es evaluable en repositorios de bioactividad?",
        )
        _bar(
            "C · Con blancos medidos", C,
            f"{targets_with_meas} / {total_structures} compuestos con ≥1 medición IC50/Ki humana (ponderado por citas)",
            "¿Cuánta química tiene ensayos cuantitativos sobre proteínas humanas?",
        )
        _bar(
            "D · Reconocidos en Reactome", D,
            f"blancos proteicos mapeados en rutas Reactome ({target_count} dianas en total)",
            "¿Cuántos de los blancos están ubicados en rutas biológicas conocidas?",
        )
        e_label = "publicaciones independientes" if e_basis == "publicaciones" else "mediciones repetidas"
        _bar(
            "E · Profundidad de evidencia", E,
            f"{replicated} / {target_count} blancos con ≥2 {e_label}",
            f"¿Cuántos blancos tienen soporte repetido? (base: {e_label}; "
            "repetir mediciones no equivale a estudios independientes)",
        )


def render_molecule_evidence_card(evidence_dict: dict[str, Any]) -> None:
    """Renders evidence indicator card for Molecule mode."""
    if not evidence_dict:
        return

    score = evidence_dict.get("score", 0.0)
    level = evidence_dict.get("level", "Media")
    n_plants = evidence_dict.get("plant_count", 0)
    n_targets = evidence_dict.get("target_count", 0)
    n_potent = evidence_dict.get("potent_target_count", 0)

    st.subheader("Nivel de Respaldo Fitoquímico y Farmacológico")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric(label="Evidencia Molecular", value=f"{int(round(score))} / 100", delta=level)
    with col2:
        st.metric(label="Plantas Fuente", value=f"{n_plants}")
    with col3:
        st.metric(label="Blancos Medidos", value=f"{n_targets}")
    with col4:
        st.metric(label="Blancos Potentes (pChEMBL ≥ 6)", value=f"{n_potent}")


def render_target_evidence_card(evidence_dict: dict[str, Any]) -> None:
    """Renders evidence indicator card for Target/Process mode."""
    if not evidence_dict:
        return

    score = evidence_dict.get("score", 0.0)
    level = evidence_dict.get("level", "Media")
    n_compounds = evidence_dict.get("active_compound_count", 0)
    n_potent = evidence_dict.get("potent_compound_count", 0)
    n_plants = evidence_dict.get("linked_plant_count", 0)

    st.subheader("Nivel de Respaldo Fitoquímico del Blanco")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric(label="Respaldo Fitoquímico", value=f"{int(round(score))} / 100", delta=level)
    with col2:
        st.metric(label="Moléculas Activas", value=f"{n_compounds}")
    with col3:
        st.metric(label="Moléculas Potentes (≥ 6)", value=f"{n_potent}")
    with col4:
        st.metric(label="Especies Vegetales", value=f"{n_plants}")
