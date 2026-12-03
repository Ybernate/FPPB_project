"""Tab 3: Target and Biological Process Search Mode ('Modo Proteína / Proceso').

Authoritative source:
- docs/ORIGINAL_REQUEST.md (Requirements R1, R3, R4, R5)
- docs/PROJECT.md (Components: app/components/tab_target_process.py)

No hard-coded "Rutas enriquecidas", no fixed evidence card, no invented CHEMBL140
export row. The pipeline is: target (or pathway -> participants -> targets) ->
ChEMBL activities -> molecule InChIKeys -> plants from the real index (review V8).
Processes map only to Reactome pathways; clinical conditions get an honest message
(review V9), never an invented link.
"""

from __future__ import annotations

import logging
from typing import Any
import pandas as pd
import streamlit as st

from app.core import build_info, chembl_client, data_loader, descriptions, scoring, reactome_client
from app.components import cards, charts, disclaimers, export

logger = logging.getLogger(__name__)

MAX_TARGET_COMPOUNDS = 50


def _resolve_mol_names(compounds: list[dict[str, Any]], limit: int = 40) -> dict[str, str]:
    """Resolves readable names for the top molecules shown (by pChEMBL), cached in ChEMBL.

    get_compounds_for_target returns only molecule IDs; this fetches pref_names for the
    most potent ones so charts/tables show human-readable labels instead of bare IDs.
    """
    def _p(c):
        try:
            return float(c.get("pchembl")) if c.get("pchembl") is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    top = sorted(
        {c.get("chembl_mol") for c in compounds if c.get("chembl_mol")},
        key=lambda m: max((_p(c) for c in compounds if c.get("chembl_mol") == m), default=0.0),
        reverse=True,
    )[:limit]
    names: dict[str, str] = {}
    for mol in top:
        info = chembl_client.get_molecule_by_chembl_id(mol)
        if info and info.get("name") and info["name"] != mol:
            names[mol] = info["name"]
    return names


def _demo_index_notice() -> None:
    """Explains that plant links come from the local index, which may be demo-only.

    The target/pathway -> molecule -> plant mapping draws plant sources from the local
    LOTUS/COCONUT index (AGENTS rule 4). In the demo index only Curcuma longa has
    occurrences, so only it can appear as a source. This is surfaced honestly rather
    than letting the user conclude the module 'only works with Curcuma'.
    """
    info = build_info.get_build_info()
    if info.get("mode") == "demo":
        st.info(
            "ℹ️ El cruce hacia plantas usa el índice local de LOTUS/COCONUT. En **modo "
            "demostración** solo *Curcuma longa* tiene datos, por lo que será la única "
            "planta fuente que aparezca. Construya el índice completo "
            "(`python scripts/prepare_data.py --download`) para cubrir todas las especies."
        )


def render_target_process_tab() -> None:
    """Renders the complete Tab 3 (Modo Proteína / Proceso) interface."""
    st.header("Exploración por Proteína o Proceso Biológico")

    _demo_index_notice()

    target_mode = st.radio(
        "Modo de búsqueda:",
        ["Proteína (Gen/Diana)", "Proceso (Ruta Reactome)"],
        key="target_radio",
        horizontal=True,
    )

    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        if "only_plants_toggle" not in st.session_state:
            st.session_state["only_plants_toggle"] = True
        only_plants = st.toggle(
            "Solo moléculas con planta fuente",
            key="only_plants_toggle",
            help="Filtra para mostrar solo moléculas presentes en LOTUS o COCONUT.",
        )
    with col_f2:
        if "pchembl_slider" not in st.session_state:
            st.session_state["pchembl_slider"] = 6.0
        pchembl_threshold = st.slider(
            "Umbral de afinidad (pChEMBL)",
            min_value=4.0,
            max_value=10.0,
            step=0.5,
            key="pchembl_slider",
            help="6.0 ≈ 1 µM; 7.0 ≈ 100 nM; 9.0 ≈ 1 nM (sub-nanomolar).",
        )

    if target_mode == "Proteína (Gen/Diana)":
        _render_protein_submode(only_plants=only_plants, pchembl_min=pchembl_threshold)
    else:
        _render_process_submode(only_plants=only_plants, pchembl_min=pchembl_threshold)


def _compounds_to_plants(
    compounds: list[dict[str, Any]],
    only_plants: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Maps ChEMBL compounds to source plants through the whole local index (review V8).

    Efficient path:
    1. Dedupe molecule IDs and resolve InChIKeys in one batched ChEMBL call.
    2. Resolve ALL resulting InChIKey blocks to plants in ONE bulk SQL query over the
       entire ``occurrences`` table (not just one species).
    Returns (molecule_rows, plant_rows, total_considered). No link is ever invented.
    """
    considered = compounds[:MAX_TARGET_COMPOUNDS]
    # Dedupe molecule IDs so repeated measurements don't trigger repeated lookups.
    unique_mol_ids = list({c.get("chembl_mol") for c in considered if c.get("chembl_mol")})

    inchikeys = chembl_client.get_inchikeys_for_molecules(unique_mol_ids)

    # One bulk query maps every block -> its plants across the whole index.
    blocks = [ik.split("-")[0] for ik in inchikeys.values() if ik]
    plants_by_block = data_loader.get_plants_for_blocks(blocks)

    molecule_rows: list[dict[str, Any]] = []
    all_plants: dict[str, dict[str, Any]] = {}

    for c in considered:
        mol = c.get("chembl_mol", "")
        ik = inchikeys.get(mol)
        plants = plants_by_block.get(ik.split("-")[0], []) if ik else []
        plant_names = [p.get("canonical_name") for p in plants if p.get("canonical_name")]
        for p in plants:
            name = p.get("canonical_name")
            if name:
                all_plants[name] = p

        if only_plants and not plant_names:
            continue

        molecule_rows.append({
            "Molécula": mol,
            "Tipo": c.get("standard_type", "IC50"),
            "Relación": c.get("standard_relation", "="),
            "Valor (nM)": c.get("valor_nM"),
            "pChEMBL": c.get("pchembl"),
            "Plantas Fuente": ", ".join(sorted(set(plant_names))) if plant_names else "Sin planta en índice",
        })

    return molecule_rows, list(all_plants.values()), len(considered)


def _render_protein_submode(only_plants: bool, pchembl_min: float) -> None:
    """Submode: search target by gene symbol or name."""
    if "protein_input" not in st.session_state:
        st.session_state["protein_input"] = ""
    query = st.text_input(
        "Símbolo génico o nombre de proteína humana",
        key="protein_input",
        placeholder="Ej. PTGS2, COX-2, ESR1, EGFR, ACHE…",
    )

    if not query or not query.strip():
        st.info("💡 Ingrese el símbolo génico o nombre de una proteína humana individual.")
        return

    targets = chembl_client.search_target_by_gene_or_name(query.strip())
    if not targets:
        st.warning(f"No se encontraron proteínas humanas individuales para '{query}' en ChEMBL.")
        return

    target = targets[0]
    tid = target.get("target_chembl_id", "")
    tname = target.get("pref_name", "")
    uniprot = target.get("uniprot", "")

    st.subheader(f"Diana: {tname} ({query.strip().upper()})")
    st.info("🧬 " + descriptions.describe_target(query.strip(), tname, target.get("target_type", "")))
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**ChEMBL Target ID:** [{tid}](https://www.ebi.ac.uk/chembl/target_report_card/{tid}/)")
    with col2:
        st.markdown(f"**UniProt:** [{uniprot}](https://www.uniprot.org/uniprotkb/{uniprot})")

    with st.status("Recuperando moléculas activas y plantas fuente…", expanded=False) as status:
        raw_compounds = chembl_client.get_compounds_for_target(tid, pchembl_min=pchembl_min, exact_only=True)
        molecule_rows, plants_found, considered = _compounds_to_plants(raw_compounds, only_plants)
        status.update(label="Recuperación completada.", state="complete")

    evidence = scoring.calculate_target_evidence_score(target, raw_compounds, plants_found)
    cards.render_target_evidence_card(evidence)
    disclaimers.render_preclinical_disclaimer()

    st.markdown("---")
    tab_plants, tab_potency, tab_quality = st.tabs([
        "🌿 Plantas Fuente", "🎯 Potencia de Moléculas", "💪 Calidad de Evidencia",
    ])
    with tab_plants:
        st.caption("¿Qué plantas aportan moléculas activas sobre esta proteína? (vínculo derivado)")
        if plants_found:
            plant_potency: dict[str, int] = {}
            for row in molecule_rows:
                for name in [n.strip() for n in str(row["Plantas Fuente"]).split(",")]:
                    if name and name != "Sin planta en índice":
                        plant_potency[name] = plant_potency.get(name, 0) + 1
            charts.render_ranked_plant_bar(plant_potency)
        else:
            st.info(
                "No se hallaron plantas en el índice para las moléculas activas de esta diana. "
                "La ausencia de datos no implica ausencia de relación biológica."
            )
    with tab_potency:
        st.caption("¿Qué moléculas son más potentes sobre esta proteína? (una marca por medición)")
        charts.render_molecule_potency(raw_compounds, mol_names=_resolve_mol_names(raw_compounds))
    with tab_quality:
        st.caption("¿Cuánta y qué tipo de evidencia respalda esta diana?")
        charts.render_evidence_quality(raw_compounds)

    st.markdown(f"**Moléculas activas (pChEMBL ≥ {pchembl_min})**")
    if molecule_rows:
        if len(raw_compounds) > considered:
            st.caption(f"Mostrando {considered} de {len(raw_compounds)} moléculas activas.")
        st.dataframe(pd.DataFrame(molecule_rows), width="stretch", height=240)
    else:
        st.info(f"No se encontraron moléculas activas con pChEMBL ≥ {pchembl_min} para esta diana.")

    from app.core import evidence as _ev
    disclaimers.render_evidence_legend([
        _ev.EvidenceCategory.MEASURED_BIOACTIVITY,
        _ev.EvidenceCategory.REPORTED_OCCURRENCE,
        _ev.EvidenceCategory.DERIVED_MULTISTEP,
    ])

    st.markdown("---")
    st.subheader("Exportación de Datos con Identificadores Estándar")
    export.render_target_downloads(target, raw_compounds, plants_found, evidence)


def _render_process_submode(only_plants: bool, pchembl_min: float) -> None:
    """Submode: search a biological process via Reactome pathway name."""
    if "pathway_input" not in st.session_state:
        st.session_state["pathway_input"] = ""
    query = st.text_input(
        "Nombre de ruta o proceso biológico",
        key="pathway_input",
        placeholder="Ej. inflamación, apoptosis, ciclo celular…",
    )

    if not query or not query.strip():
        st.info(
            "💡 Ingrese un proceso biológico (ej. inflamación, apoptosis). Esta herramienta "
            "busca rutas de Reactome, no enfermedades."
        )
        return

    result = reactome_client.search_pathways(query.strip())
    pathways = result.get("pathways", [])

    # Honest handling when nothing matches — including clinical conditions (review V9).
    if not pathways:
        st.warning(
            f"No encontré rutas de Reactome para '{query}'. Esta herramienta busca procesos "
            "biológicos, no enfermedades ni condiciones clínicas."
        )
        near = result.get("near_matches", [])
        if near:
            st.markdown(
                "**Rutas con nombres cercanos en el índice:** "
                + ", ".join(reactome_client.translate_pathway_name(n) for n in near)
            )
        return

    st.subheader(f"Rutas Biológicas Asociadas a '{query}' ({len(pathways)} encontradas)")
    st.dataframe(
        pd.DataFrame([
            {
                "Identificador": p.get("stId"),
                "Ruta (ES)": reactome_client.translate_pathway_name(p.get("name", "")),
                "Nombre original (EN)": p.get("name"),
            }
            for p in pathways[:20]
        ]),
        width="stretch",
        height=220,
    )
    st.caption("Traducción asistida al español; el nombre original en inglés se conserva.")

    top_pw = pathways[0]
    stid = top_pw.get("stId", "")
    participants = reactome_client.get_pathway_participants(stid)

    pw_name_es = reactome_client.translate_pathway_name(top_pw.get("name", ""), st_id=stid)
    # Plain-language explanation of the process for any reader.
    proc_desc = descriptions.describe_process(top_pw.get("name", ""))
    pw_desc = proc_desc or descriptions.describe_pathway(stid)
    if pw_desc:
        st.info(f"📖 **{pw_name_es}** — {pw_desc}")
    st.markdown(
        f"**Dianas proteicas participantes en** *{pw_name_es}*: {len(participants)} proteínas"
    )
    if participants:
        st.markdown(f"`{', '.join(participants[:15])}`" + ("…" if len(participants) > 15 else ""))

    # Two separate evidence layers (reviewer D.2): membership vs measurement.
    st.info(
        "🔗 **Dos capas de evidencia distintas.** La pertenencia a la ruta proviene de la "
        "curación de **Reactome**; las mediciones de actividad provienen de **ChEMBL**. "
        "Que una molécula medida toque una proteína de la ruta **no** implica que regule la "
        "ruta completa; el vínculo planta↔ruta es una inferencia de varios pasos."
    )

    # Real target -> molecule -> plant pipeline for the top pathway (review V8).
    # A pathway can have 100+ participant targets; we cross them CONCURRENTLY with a cap
    # so the search returns in seconds instead of hanging on sequential network calls.
    with st.status("Cruzando participantes con bioactividad y plantas…", expanded=False) as status:
        pathway_targets = chembl_client.search_targets_by_uniprots(participants)
        target_ids = [t.get("target_chembl_id", "") for t in pathway_targets if t.get("target_chembl_id")]
        n_targets_total = len(target_ids)
        all_compounds = chembl_client.get_compounds_for_targets(
            target_ids, pchembl_min=pchembl_min, exact_only=True, max_targets=15
        )
        molecule_rows, plants_found, considered = _compounds_to_plants(all_compounds, only_plants)
        status.update(label="Cruce completado.", state="complete")

    if n_targets_total > 15:
        st.warning(
            f"⚠️ Resultado **parcial**: se analizaron 15 de {n_targets_total} proteínas "
            "participantes (para mantener la respuesta ágil). Los gráficos y rankings "
            "reflejan ese subconjunto."
        )

    evidence = scoring.calculate_target_evidence_score(
        {"pref_name": pw_name_es}, all_compounds, plants_found
    )
    cards.render_target_evidence_card(evidence)
    disclaimers.render_preclinical_disclaimer()

    st.markdown("---")
    # Charts are all driven by THIS process's compounds (all_compounds), so changing the
    # process changes the graphs. Nothing reuses a global/previous result (fixes 3.7).
    tab_plants_p, tab_potency_p, tab_quality_p = st.tabs([
        "🌿 Plantas Fuente", "🎯 Potencia de Moléculas", "💪 Calidad de Evidencia",
    ])
    with tab_plants_p:
        st.caption(f"Plantas que aportan moléculas activas sobre proteínas de *{pw_name_es}*.")
        if plants_found:
            plant_potency: dict[str, int] = {}
            for row in molecule_rows:
                for name in [n.strip() for n in str(row["Plantas Fuente"]).split(",")]:
                    if name and name != "Sin planta en índice":
                        plant_potency[name] = plant_potency.get(name, 0) + 1
            charts.render_ranked_plant_bar(plant_potency)
            if molecule_rows:
                st.dataframe(pd.DataFrame(molecule_rows), width="stretch", height=220)
        else:
            st.info("No se hallaron plantas en el índice para las moléculas activas de esta ruta.")
    with tab_potency_p:
        st.caption(f"¿Qué moléculas son más potentes sobre las proteínas de *{pw_name_es}*? ({len(all_compounds)} mediciones)")
        charts.render_molecule_potency(all_compounds, mol_names=_resolve_mol_names(all_compounds))
    with tab_quality_p:
        st.caption(f"Composición de la evidencia para *{pw_name_es}*.")
        charts.render_evidence_quality(all_compounds)

    from app.core import evidence as _ev
    disclaimers.render_evidence_legend([
        _ev.EvidenceCategory.PATHWAY_MEMBERSHIP,
        _ev.EvidenceCategory.MEASURED_BIOACTIVITY,
        _ev.EvidenceCategory.DERIVED_MULTISTEP,
    ])

    st.markdown("---")
    st.subheader("Exportación de Datos con Identificadores Estándar")
    export.render_target_downloads(
        {"pref_name": pw_name_es, "target_chembl_id": stid, "uniprot": ", ".join(participants[:5])},
        all_compounds,
        plants_found,
        evidence,
    )
