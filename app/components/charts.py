"""Interactive Plotly visualizations for 'Conoce tu planta'.

Authoritative source:
- ORIGINAL_REQUEST.md (Requirement R5)
- PROJECT.md (Components: app/components/charts.py)
"""

from __future__ import annotations

import math
from typing import Any, Optional
import plotly.graph_objects as go
import streamlit as st


def render_data_funnel(
    compounds: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    reactome_data: Optional[dict[str, Any]] = None,
) -> None:
    """Renders 6-stage attrition data funnel from raw botanical records to enriched pathways."""
    r_data = reactome_data or {}

    total_records = len(compounds)
    unique_structures = len({
        c.get("inchikey_block1") or (c.get("inchikey", "").split("-")[0] if "-" in c.get("inchikey", "") else c.get("inchikey"))
        for c in compounds
        if c.get("inchikey") or c.get("inchikey_block1")
    }) or total_records

    chembl_matches = len({
        c.get("chembl_id")
        for c in compounds
        if c.get("chembl_id") and str(c.get("chembl_id")).upper().startswith("CHEMBL")
    })

    mols_with_activity = len({
        a.get("chembl_mol")
        for a in activities
        if a.get("chembl_mol")
    })

    unique_targets = len({
        a.get("uniprot")
        for a in activities
        if a.get("uniprot")
    })

    not_found = r_data.get("not_found_count", 0)
    reactome_targets = max(0, unique_targets - not_found) if unique_targets > 0 else 0

    # Labels name the UNIT of each stage (records vs structures vs molecules vs
    # proteins) because these are different units of analysis, not one shrinking count.
    stages = [
        "1. Registros de ocurrencia (LOTUS/COCONUT)",
        "2. Estructuras distintas (InChIKey bloque 1)",
        "3. Moléculas con estructura en ChEMBL",
        "4. Moléculas con bioactividad humana IC50/Ki",
        "5. Proteínas humanas individuales medidas",
        "6. Proteínas reconocidas en Reactome",
    ]
    # Genuine values — zeros are shown as zero (not forced to 1), so an empty stage
    # reads honestly instead of looking like it has one record (review: funnel zeros).
    values = [
        total_records,
        unique_structures,
        chembl_matches,
        mols_with_activity,
        unique_targets,
        reactome_targets,
    ]

    if total_records == 0:
        st.info("No hay registros de compuestos para construir el embudo de evidencia.")
        return

    fig = go.Figure(
        go.Funnel(
            y=stages,
            x=values,
            textinfo="value+percent previous",
            textposition="inside",
            marker={
                "color": ["#1B4332", "#2D6A4F", "#40916C", "#52B788", "#74C69D", "#A3E4D7"],
                "line": {"width": 1, "color": "#D9E2D5"},
            },
            connector={"line": {"color": "#C8E6C9", "width": 1}},
        )
    )

    fig.update_layout(
        title={
            "text": "<b>De registros botánicos a rutas biológicas</b>",
            "font": {"size": 16, "color": "#1B4332"},
            "x": 0.5,
            "xanchor": "center",
        },
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 20},
        height=340,
        font={"family": "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"},
    )

    st.plotly_chart(fig)
    st.caption(
        "Cada etapa cuenta una cosa distinta (registros, estructuras, moléculas, proteínas): "
        "es la pérdida de información al pasar de 'qué contiene la planta' a 'qué se ha medido', "
        "no una reducción de una misma cantidad."
    )
    # Honest empty-stage callout.
    first_zero = next((stages[i] for i, v in enumerate(values) if v == 0), None)
    if first_zero:
        st.caption(f"ℹ️ A partir de «{first_zero}» no hay datos todavía para esta planta.")


def render_tripartite_network(
    plant_name: str,
    compounds: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    max_compounds: int = 8,
    max_targets: int = 25,
) -> None:
    """Renders a guided tripartite interactive network: Plant -> Compounds -> Targets.
    
    Visually reveals single-molecule dominance (e.g. Curcumin radiating dozens of edges).
    """
    if not compounds or not activities:
        st.info("No hay suficientes interacciones moleculares para construir el grafo de red.")
        return

    # Count distinct targets per compound and measurements per (mol, target) edge.
    mol_target_map: dict[str, set[str]] = {}
    mol_name_map: dict[str, str] = {}
    target_name_map: dict[str, str] = {}
    edge_measurements: dict[tuple[str, str], int] = {}
    target_measurements: dict[str, int] = {}

    for c in compounds:
        cid = c.get("chembl_id")
        if cid:
            mol_name_map[cid] = c.get("nombre") or c.get("name") or cid

    for a in activities:
        mol = a.get("chembl_mol")
        u = a.get("uniprot")
        t_name = a.get("target_pref_name") or a.get("target") or u
        if mol and u:
            mol_target_map.setdefault(mol, set()).add(u)
            target_name_map[u] = t_name
            edge_measurements[(mol, u)] = edge_measurements.get((mol, u), 0) + 1
            target_measurements[u] = target_measurements.get(u, 0) + 1

    # Select top compounds by distinct-target count, tie-broken by ID for determinism.
    sorted_mols = sorted(
        mol_target_map.keys(),
        key=lambda m: (len(mol_target_map[m]), m),
        reverse=True,
    )[:max_compounds]
    if not sorted_mols:
        return

    # Prioritise targets deterministically: most measurements first, then name — so the
    # truncation keeps a meaningful, reproducible set (not an arbitrary set ordering).
    candidate_targets: set[str] = set()
    for m in sorted_mols:
        candidate_targets.update(mol_target_map[m])
    target_list = sorted(
        candidate_targets,
        key=lambda u: (target_measurements.get(u, 0), u),
        reverse=True,
    )[:max_targets]

    # Coordinate layout
    # Layer 0: Plant (x=0)
    # Layer 1: Molecules (x=1)
    # Layer 2: Targets (x=2)
    edge_x = []
    edge_y = []

    # Plant coords
    plant_y = 0.5

    # Mol coords
    n_mols = len(sorted_mols)
    mol_coords = {}
    for i, m in enumerate(sorted_mols):
        y = (i + 1) / (n_mols + 1)
        mol_coords[m] = (1.0, y)
        # Edge Plant -> Mol
        edge_x.extend([0.0, 1.0, None])
        edge_y.extend([plant_y, y, None])

    # Target coords
    n_targets = len(target_list)
    target_coords = {}
    for j, t in enumerate(target_list):
        y = (j + 1) / (n_targets + 1)
        target_coords[t] = (2.0, y)

    # Mol -> Target edges, bucketed into width tiers by measurement count so thicker
    # lines = more qualifying measurements (Plotly can't vary width within one trace).
    tier_edges: dict[float, tuple[list, list]] = {1.0: ([], []), 2.0: ([], []), 3.5: ([], [])}
    for m in sorted_mols:
        mx, my = mol_coords[m]
        for t in mol_target_map[m]:
            if t in target_coords:
                tx, ty = target_coords[t]
                n = edge_measurements.get((m, t), 1)
                width = 3.5 if n >= 5 else (2.0 if n >= 2 else 1.0)
                tier_edges[width][0].extend([mx, tx, None])
                tier_edges[width][1].extend([my, ty, None])

    edge_traces = [
        go.Scatter(
            x=ex, y=ey,
            line={"width": w, "color": "rgba(45, 106, 79, 0.28)"},
            hoverinfo="none", mode="lines",
        )
        for w, (ex, ey) in tier_edges.items() if ex
    ]

    # Nodes trace
    node_x = [0.0]
    node_y = [plant_y]
    node_text = [f"🌿 <b>{plant_name}</b> (Planta fuente)"]
    node_color = ["#1B4332"]
    node_size = [36]

    # Add molecules
    for m in sorted_mols:
        mx, my = mol_coords[m]
        t_cnt = len(mol_target_map[m])
        m_label = mol_name_map.get(m, m)
        node_x.append(mx)
        node_y.append(my)
        # Node size encodes distinct-target count; tooltip states both counts clearly.
        n_meas_mol = sum(edge_measurements.get((m, u), 0) for u in mol_target_map[m])
        node_text.append(
            f"🧪 <b>{m_label}</b> ({m})<br>Blancos distintos: {t_cnt}<br>Mediciones: {n_meas_mol}"
        )
        node_color.append("#D97706" if t_cnt >= 20 else "#2D6A4F")
        node_size.append(max(16, min(32, 14 + t_cnt // 4)))

    # Add targets; size encodes number of qualifying measurements on that protein.
    for t in target_list:
        tx, ty = target_coords[t]
        t_label = target_name_map.get(t, t)
        tn = target_measurements.get(t, 0)
        node_x.append(tx)
        node_y.append(ty)
        node_text.append(f"🎯 <b>{t_label}</b> ({t})<br>Mediciones: {tn}")
        node_color.append("#0284C7")
        node_size.append(max(10, min(22, 8 + tn)))

    node_trace = go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=["Planta"] + [mol_name_map.get(m, m)[:12] for m in sorted_mols] + ["" for _ in target_list],
        textposition="top center",
        hoverinfo="text",
        hovertext=node_text,
        marker={
            "color": node_color,
            "size": node_size,
            "line": {"width": 1.5, "color": "#FFFFFF"},
        },
    )

    fig = go.Figure(
        data=[*edge_traces, node_trace],
        layout=go.Layout(
            title={
                "text": "<b>Quién aporta los blancos: Planta → Moléculas → Proteínas</b>",
                "font": {"size": 16, "color": "#1B4332"},
                "x": 0.5,
                "xanchor": "center",
            },
            showlegend=False,
            hovermode="closest",
            margin={"b": 20, "l": 20, "r": 20, "t": 40},
            xaxis={"showgrid": False, "zeroline": False, "showticklabels": False},
            yaxis={"showgrid": False, "zeroline": False, "showticklabels": False},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            height=400,
        ),
    )

    st.plotly_chart(fig)
    st.caption(
        "Tamaño del nodo de molécula = número de blancos distintos; grosor de línea = "
        "número de mediciones. Si una sola molécula irradia casi todas las conexiones, la "
        "cobertura de la planta depende de ese compuesto, no de la planta entera."
    )


def _pathway_molecule_hover(
    pathway: dict[str, Any],
    activities: list[dict[str, Any]],
    max_items: int = 5,
) -> str:
    """Builds the V6 hover: which proteins and molecules drive this pathway.

    Intersects the pathway's known participant UniProts (when present on the pathway
    dict as ``participants``) with the measured activities to name the molecules that
    actually hit the pathway, with their best pChEMBL. Falls back to counts only.
    """
    participants = set(pathway.get("participants") or [])
    lines: list[str] = []

    if participants:
        # proteins in this pathway that we measured
        measured = [
            a for a in activities
            if a.get("uniprot") in participants and a.get("pchembl") is not None
        ]
        proteins = sorted({a.get("uniprot") for a in measured if a.get("uniprot")})
        if proteins:
            shown = proteins[:max_items]
            lines.append(
                "Proteínas: " + ", ".join(shown)
                + (f" +{len(proteins) - len(shown)} más" if len(proteins) > len(shown) else "")
            )

        # molecules -> best pChEMBL on this pathway's proteins
        mol_best: dict[str, float] = {}
        mol_n: dict[str, int] = {}
        for a in measured:
            mol = a.get("chembl_mol")
            try:
                p = float(a.get("pchembl"))
            except (TypeError, ValueError):
                continue
            if mol:
                mol_n[mol] = mol_n.get(mol, 0) + 1
                mol_best[mol] = max(mol_best.get(mol, 0.0), p)
        if mol_best:
            top = sorted(mol_best.items(), key=lambda kv: kv[1], reverse=True)[:max_items]
            lines.append(
                "Moléculas: "
                + ", ".join(f"{m} (n={mol_n[m]}, pChEMBL máx {v:.1f})" for m, v in top)
            )
            # per-pathway dominance (R4 honesty)
            total_meas = sum(mol_n.values())
            top_mol, top_cnt = max(mol_n.items(), key=lambda kv: kv[1])
            if total_meas:
                share = 100.0 * top_cnt / total_meas
                if share >= 50.0:
                    lines.append(f"⚠️ {share:.0f}% de las mediciones provienen de {top_mol}")

    return ("<br>" + "<br>".join(lines)) if lines else ""


def render_pathway_bar_chart(
    pathways: list[dict[str, Any]],
    activities: Optional[list[dict[str, Any]]] = None,
    max_pathways: int = 12,
) -> None:
    """Renders a horizontal bar chart of enriched Reactome pathways by -log10(FDR).

    Names are shown in Spanish (review V5); the English original and the driving
    molecules appear on hover (review V6). The carbonic-anhydrase panel bias is
    flagged by stId so it survives translation (review V5). No pChEMBL claim is made
    in the title because enrichment is computed over the measured targets as supplied
    (review X2).
    """
    from app.core import reactome_client  # local import to avoid a cycle

    if not pathways:
        st.info("No se encontraron rutas biológicas enriquecidas para el conjunto de dianas.")
        return

    activities = activities or []
    top_p = pathways[:max_pathways]

    names, neg_log_fdrs, colors, custom_texts, patterns = [], [], [], [], []

    for p in reversed(top_p):
        en_name = p.get("name") or p.get("ruta") or p.get("stId", "")
        st_id = p.get("stId") or p.get("id") or ""
        es_name = reactome_client.translate_pathway_name(en_name, st_id=st_id)
        fdr = float(p.get("fdr", 1.0))
        neg_log = min(16.0, -math.log10(max(fdr, 1e-16)))
        found = p.get("entities_found", 0)
        total = p.get("entities_total", 0)

        is_bias = reactome_client.is_ca_panel_pathway(p)

        display = es_name[:45] + ("…" if len(es_name) > 45 else "")
        names.append(display)
        neg_log_fdrs.append(round(neg_log, 2))
        # Okabe-Ito: orange for the flagged bias, bluish-green otherwise.
        colors.append("#E69F00" if is_bias else "#009E73")
        # Redundant encoding so colour is never the only cue (scientific-viz rule).
        patterns.append("/" if is_bias else "")
        hover = (
            f"<b>{es_name}</b><br><i>{en_name}</i> · {st_id}"
            f"<br>FDR: {fdr:.2e}<br>Dianas: {found}/{total}"
            + _pathway_molecule_hover(p, activities)
            + ("<br>⚠️ <i>Posible sesgo de panel de isoformas (anhidrasa carbónica)</i>" if is_bias else "")
        )
        custom_texts.append(hover)

    fig = go.Figure(
        go.Bar(
            x=neg_log_fdrs,
            y=names,
            orientation="h",
            marker={
                "color": colors,
                "line": {"width": 1, "color": "#D9E2D5"},
                "pattern": {"shape": patterns},
            },
            hovertext=custom_texts,
            hoverinfo="text",
        )
    )
    fig.update_layout(
        title={
            "text": "<b>Rutas Reactome Enriquecidas (−log₁₀ FDR)</b>",
            "font": {"size": 16, "color": "#1B4332"},
            "x": 0.5,
            "xanchor": "center",
        },
        xaxis_title="Significancia estadística (−log₁₀ FDR)",
        yaxis_title="",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 40},
        height=380,
        font={"family": "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"},
    )
    st.plotly_chart(fig)


def render_compound_plants_bar(plants: list[dict[str, Any]], max_plants: int = 15) -> None:
    """Horizontal bars of reference counts per source plant for a molecule (review V7)."""
    if not plants:
        st.info("No se encontraron especies vegetales asociadas a este compuesto.")
        return

    ranked = sorted(
        plants,
        key=lambda p: (p.get("n_refs") or p.get("reference_count", 1) or 1),
        reverse=True,
    )[:max_plants]
    names = [p.get("canonical_name", "?") for p in reversed(ranked)]
    refs = [p.get("n_refs") or p.get("reference_count", 1) or 1 for p in reversed(ranked)]
    sources = [str(p.get("source_db", "LOTUS")) for p in reversed(ranked)]

    # Okabe-Ito by source, with a text label so colour is not the only cue.
    palette = {"LOTUS": "#0072B2", "COCONUT": "#D55E00", "both": "#009E73", "LOTUS+COCONUT": "#009E73"}
    colors = [palette.get(s, "#009E73") for s in sources]

    fig = go.Figure(
        go.Bar(
            x=refs, y=names, orientation="h",
            marker={"color": colors, "line": {"width": 1, "color": "#D9E2D5"}},
            text=sources, textposition="outside",
            hovertext=[f"<b>{n}</b><br>Referencias: {r}<br>Fuente: {s}" for n, r, s in zip(names, refs, sources)],
            hoverinfo="text",
        )
    )
    fig.update_layout(
        title={"text": "<b>Plantas fuente (referencias por especie)</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Número de referencias (no es cero cuando falta: ausencia marcada aparte)",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 40, "t": 40, "b": 40}, height=360,
    )
    st.plotly_chart(fig)


def render_target_dotplot(activities: list[dict[str, Any]], max_targets: int = 25) -> None:
    """Dot plot of pChEMBL per target, one point per measurement (review V7).

    Keeps replicates (does not average), marks censored relations with hollow markers,
    shows a strip for measurements without pChEMBL, and a reference line at pChEMBL 6.
    """
    if not activities:
        st.info("No se registran mediciones de bioactividad sobre proteínas humanas.")
        return

    with_p = [a for a in activities if a.get("pchembl") is not None]
    without_p = [a for a in activities if a.get("pchembl") is None]

    # Order targets by best pChEMBL.
    best: dict[str, float] = {}
    for a in with_p:
        t = a.get("target") or a.get("target_pref_name") or a.get("uniprot") or "?"
        try:
            best[t] = max(best.get(t, 0.0), float(a.get("pchembl")))
        except (TypeError, ValueError):
            pass
    order = [t for t, _ in sorted(best.items(), key=lambda kv: kv[1])][-max_targets:]

    fig = go.Figure()
    xs_solid, ys_solid, xs_hollow, ys_hollow, hov_s, hov_h = [], [], [], [], [], []
    for a in with_p:
        t = a.get("target") or a.get("target_pref_name") or a.get("uniprot") or "?"
        if t not in order:
            continue
        try:
            p = float(a.get("pchembl"))
        except (TypeError, ValueError):
            continue
        rel = a.get("relacion") or a.get("standard_relation", "=")
        label = f"{a.get('chembl_mol', '')} · {a.get('tipo') or a.get('standard_type', '')} {rel} pChEMBL {p:.2f}"
        if rel == "=":
            xs_solid.append(p); ys_solid.append(t); hov_s.append(label)
        else:
            xs_hollow.append(p); ys_hollow.append(t); hov_h.append(label)

    if xs_solid:
        fig.add_trace(go.Scatter(
            x=xs_solid, y=ys_solid, mode="markers", name="relación = (exacta)",
            marker={"color": "#0072B2", "size": 9, "line": {"width": 1, "color": "#FFFFFF"}},
            hovertext=hov_s, hoverinfo="text",
        ))
    if xs_hollow:
        fig.add_trace(go.Scatter(
            x=xs_hollow, y=ys_hollow, mode="markers", name="relación censurada (> o <)",
            marker={"color": "rgba(0,0,0,0)", "size": 10, "line": {"width": 1.5, "color": "#0072B2"}},
            hovertext=hov_h, hoverinfo="text",
        ))

    fig.add_vline(x=6.0, line_dash="dash", line_color="#D55E00",
                  annotation_text="pChEMBL 6 (1 µM)", annotation_position="top")

    title = "<b>Potencia por blanco (pChEMBL, una marca por medición)</b>"
    if without_p:
        title += f"<br><span style='font-size:11px'>{len(without_p)} mediciones sin pChEMBL mostradas aparte, no descartadas</span>"
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="pChEMBL (mayor = más potente)", yaxis_title="",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 60, "b": 40}, height=max(360, 18 * len(order) + 120),
        legend={"orientation": "h", "y": -0.15},
    )
    st.plotly_chart(fig)

    if without_p:
        st.caption(f"ℹ️ {len(without_p)} medición(es) sin valor pChEMBL no se grafican como 0; se listan en la tabla.")


def render_ranked_plant_bar(plant_potency: dict[str, int], max_plants: int = 15) -> None:
    """Horizontal bars ranking plants by number of potent molecules (review V8)."""
    if not plant_potency:
        st.info("No hay plantas que graficar para esta diana o ruta.")
        return
    items = sorted(plant_potency.items(), key=lambda kv: kv[1])[-max_plants:]
    names = [k for k, _ in items]
    counts = [v for _, v in items]
    fig = go.Figure(go.Bar(
        x=counts, y=names, orientation="h",
        marker={"color": "#009E73", "line": {"width": 1, "color": "#D9E2D5"}},
        hovertext=[f"<b>{n}</b><br>Moléculas activas: {c}" for n, c in zip(names, counts)],
        hoverinfo="text",
    ))
    fig.update_layout(
        title={"text": "<b>Plantas por número de moléculas activas</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Moléculas activas (recuento)",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 40}, height=max(300, 22 * len(names) + 100),
    )
    st.plotly_chart(fig)


def render_phytochemical_composition(
    compounds: list[dict[str, Any]], max_compounds: int = 20
) -> None:
    """Ranked bar of reported compounds by supporting references (reviewer A.2).

    Answers: which compounds dominate the REPORTED phytochemical evidence. The x-axis is
    the number of supporting references — explicitly NOT abundance or concentration;
    literature frequency says nothing about how much of a metabolite the plant contains.
    """
    if not compounds:
        st.info("No hay compuestos reportados para esta planta.")
        return

    def _refs(c: dict[str, Any]) -> int:
        try:
            return int(c.get("n_refs") or c.get("reference_count", 0) or 0)
        except (TypeError, ValueError):
            return 0

    ranked = sorted(compounds, key=_refs, reverse=True)[:max_compounds]
    names = [(c.get("name") or c.get("nombre") or c.get("inchikey_block1") or "?") for c in reversed(ranked)]
    refs = [_refs(c) for c in reversed(ranked)]
    hover = []
    for c in reversed(ranked):
        src = str(c.get("source_db", "LOTUS"))
        hover.append(
            f"<b>{c.get('name') or c.get('inchikey_block1')}</b>"
            f"<br>InChIKey: {c.get('inchikey', '')}"
            f"<br>Referencias: {_refs(c)}"
            f"<br>Fuente: {src}"
            f"<br>ChEMBL: {c.get('chembl_id') or 'sin coincidencia'}"
        )

    fig = go.Figure(go.Bar(
        x=refs, y=names, orientation="h",
        marker={"color": "#2D6A4F", "line": {"width": 1, "color": "#D9E2D5"}},
        hovertext=hover, hoverinfo="text",
    ))
    fig.update_layout(
        title={"text": "<b>Composición fitoquímica reportada (por referencias)</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Número de referencias que reportan el compuesto",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 40}, height=max(320, 20 * len(names) + 120),
    )
    st.plotly_chart(fig)
    st.caption(
        "El eje mide cuántas publicaciones reportan el compuesto, **no** su abundancia ni "
        "concentración en la planta."
    )


def render_target_evidence_bubble(activities: list[dict[str, Any]], max_targets: int = 25) -> None:
    """Bubble chart: best pChEMBL vs target, bubble size = independent measurements.

    Answers (reviewer B.3): which targets have the strongest experimental support —
    distinguishing one very potent measurement from many supporting measurements. Uses
    distinct ChEMBL documents as the size when provenance exists, else measurement rows.
    """
    if not activities:
        st.info("No hay mediciones de bioactividad para graficar.")
        return

    by_target: dict[str, dict[str, Any]] = {}
    for a in activities:
        t = a.get("target") or a.get("target_pref_name") or a.get("uniprot")
        if not t:
            continue
        try:
            p = float(a.get("pchembl")) if a.get("pchembl") is not None else None
        except (TypeError, ValueError):
            p = None
        d = by_target.setdefault(t, {"best": None, "rows": 0, "docs": set(), "types": set()})
        d["rows"] += 1
        if a.get("document_chembl_id"):
            d["docs"].add(a["document_chembl_id"])
        if a.get("tipo") or a.get("standard_type"):
            d["types"].add(a.get("tipo") or a.get("standard_type"))
        if p is not None:
            d["best"] = p if d["best"] is None else max(d["best"], p)

    rows = [(t, v) for t, v in by_target.items() if v["best"] is not None]
    if not rows:
        st.info("Ninguna medición tiene pChEMBL para ubicar en el gráfico.")
        return
    rows.sort(key=lambda kv: kv[1]["best"])
    rows = rows[-max_targets:]

    xs, ys, sizes, hover = [], [], [], []
    for t, v in rows:
        support = len(v["docs"]) if v["docs"] else v["rows"]
        support_kind = "publicaciones" if v["docs"] else "mediciones"
        xs.append(v["best"]); ys.append(t)
        sizes.append(max(8, min(44, 8 + support * 6)))
        hover.append(
            f"<b>{t}</b><br>Mejor pChEMBL: {v['best']:.2f}"
            f"<br>Soporte: {support} {support_kind}"
            f"<br>Ensayos: {', '.join(sorted(v['types'])) or 'n/d'}"
        )

    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="markers",
        marker={"size": sizes, "color": "#0072B2", "opacity": 0.65,
                "line": {"width": 1, "color": "#FFFFFF"}},
        hovertext=hover, hoverinfo="text",
    ))
    fig.add_vline(x=6.0, line_dash="dash", line_color="#D55E00",
                  annotation_text="pChEMBL 6", annotation_position="top")
    fig.update_layout(
        title={"text": "<b>Fuerza de la evidencia por blanco</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Mejor pChEMBL observado", yaxis_title="",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 40}, height=max(320, 20 * len(rows) + 120),
    )
    st.plotly_chart(fig)
    st.caption(
        "Posición = potencia máxima; tamaño = cuánto soporte independiente tiene el blanco. "
        "Repetir mediciones no equivale a estudios independientes."
    )


def render_enrichment_bubble(
    pathways: list[dict[str, Any]], max_pathways: int = 20
) -> None:
    """Enrichment bubble plot: coverage vs significance, size = entities found (reviewer D.1).

    Reveals what the bar chart cannot: a pathway may be very significant yet cover few of
    its participants (or vice versa).
    """
    from app.core import reactome_client

    if not pathways:
        st.info("No hay rutas enriquecidas para graficar.")
        return

    xs, ys, sizes, hover, colors = [], [], [], [], []
    for p in pathways[:max_pathways]:
        found = int(p.get("entities_found", 0) or 0)
        total = int(p.get("entities_total", 0) or 0)
        if total <= 0:
            continue
        coverage = found / total
        fdr = float(p.get("fdr", 1.0) or 1.0)
        neg_log = min(16.0, -math.log10(max(fdr, 1e-16)))
        st_id = p.get("stId") or p.get("id") or ""
        es = reactome_client.translate_pathway_name(p.get("name", ""), st_id=st_id)
        xs.append(round(coverage, 3)); ys.append(round(neg_log, 2))
        sizes.append(max(8, min(44, 6 + found * 2)))
        colors.append("#E69F00" if reactome_client.is_ca_panel_pathway(p) else "#009E73")
        hover.append(
            f"<b>{es}</b> · {st_id}<br>Cobertura: {found}/{total} ({coverage:.0%})"
            f"<br>FDR: {fdr:.2e}<br>−log₁₀FDR: {neg_log:.2f}"
        )
    if not xs:
        st.info("Las rutas no traen cobertura de participantes para el gráfico de burbujas.")
        return

    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="markers",
        marker={"size": sizes, "color": colors, "opacity": 0.7,
                "line": {"width": 1, "color": "#FFFFFF"}},
        hovertext=hover, hoverinfo="text",
    ))
    fig.update_layout(
        title={"text": "<b>Enriquecimiento: cobertura vs significancia</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Cobertura de la ruta (proteínas medidas / participantes)",
        yaxis_title="Significancia (−log₁₀ FDR)",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 40, "b": 40}, height=380,
    )
    st.plotly_chart(fig)
    st.caption(
        "Tamaño de burbuja = proteínas medidas en la ruta. El enriquecimiento no demuestra "
        "activación, inhibición ni eficacia terapéutica."
    )


def render_evidence_quality(activities: list[dict[str, Any]]) -> None:
    """Breaks down the measurements supporting a target/process (reviewer C.3).

    Shows how much evidence actually supports the result: IC50 vs Ki, exact vs censored
    relations, pChEMBL availability, and distinct supporting publications when known.
    """
    if not activities:
        st.info("No hay mediciones para describir la calidad de la evidencia.")
        return

    n = len(activities)
    ic50 = sum(1 for a in activities if (a.get("tipo") or a.get("standard_type")) == "IC50")
    ki = sum(1 for a in activities if (a.get("tipo") or a.get("standard_type")) == "Ki")
    exact = sum(1 for a in activities if (a.get("relacion") or a.get("standard_relation", "=")) == "=")
    censored = n - exact
    with_p = sum(1 for a in activities if a.get("pchembl") is not None)
    docs = {a.get("document_chembl_id") for a in activities if a.get("document_chembl_id")}

    labels = ["IC50", "Ki", "Relación exacta (=)", "Relación censurada (>,<)", "Con pChEMBL", "Sin pChEMBL"]
    values = [ic50, ki, exact, censored, with_p, n - with_p]
    colors = ["#0072B2", "#56B4E9", "#009E73", "#E69F00", "#2D6A4F", "#999999"]

    fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h",
        marker={"color": colors, "line": {"width": 1, "color": "#D9E2D5"}},
        text=values, textposition="outside",
    ))
    fig.update_layout(
        title={"text": "<b>Calidad y composición de la evidencia</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title=f"Mediciones (total {n})", yaxis_title="",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 40, "t": 40, "b": 40}, height=320,
    )
    st.plotly_chart(fig)
    cap = f"{n} mediciones en total. "
    if docs:
        cap += f"{len(docs)} publicaciones distintas (ChEMBL document). "
    else:
        cap += "Sin identificador de publicación en estos datos. "
    cap += "IC50 y Ki no son intercambiables; se mantienen separados."
    st.caption(cap)


def render_botanical_distribution(plants: list[dict[str, Any]], max_plants: int = 15) -> None:
    """Botanical distribution distinguishing records, references and source (reviewer B.1).

    Separates the measurements that the old single-bar chart conflated: number of source
    records vs number of supporting references, coloured by source database.
    """
    if not plants:
        st.info("No se encontraron especies vegetales asociadas a este compuesto.")
        return

    def _refs(p: dict[str, Any]) -> int:
        try:
            return int(p.get("n_refs") or p.get("reference_count", 0) or 0)
        except (TypeError, ValueError):
            return 0

    ranked = sorted(plants, key=_refs, reverse=True)[:max_plants]
    names = [p.get("canonical_name", "?") for p in reversed(ranked)]
    refs = [_refs(p) for p in reversed(ranked)]
    sources = [str(p.get("source_db", "LOTUS")) for p in reversed(ranked)]
    n_species = len({p.get("canonical_name") for p in plants if p.get("canonical_name")})

    palette = {"LOTUS": "#0072B2", "COCONUT": "#D55E00"}
    colors = [palette.get(s.split(",")[0].strip(), "#009E73") for s in sources]

    fig = go.Figure(go.Bar(
        x=refs, y=names, orientation="h",
        marker={"color": colors, "line": {"width": 1, "color": "#D9E2D5"}},
        text=sources, textposition="outside",
        hovertext=[f"<b>{n}</b><br>Referencias: {r}<br>Fuente: {s}" for n, r, s in zip(names, refs, sources)],
        hoverinfo="text",
    ))
    fig.update_layout(
        title={"text": f"<b>Distribución botánica — {n_species} especie(s) distinta(s)</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="Referencias que reportan el compuesto en la especie",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 40, "t": 40, "b": 40}, height=max(320, 20 * len(names) + 120),
    )
    st.plotly_chart(fig)
    st.caption(
        "Registros de ocurrencia, referencias de soporte, especies distintas y base fuente "
        "son medidas diferentes y no deben confundirse."
    )


def render_pathway_evidence_detail(
    pathways: list[dict[str, Any]],
    activities: list[dict[str, Any]],
) -> None:
    """Per-pathway evidence explorer (reviewer D.2): which proteins and molecules
    contribute to a chosen enriched pathway, showing the two evidence layers separately.

    Uses a selectbox (robust and testable) rather than chart click events. Pathway
    membership (Reactome) and measured molecules (ChEMBL) are presented as distinct
    layers, never implying a molecule regulates the whole pathway.
    """
    from app.core import reactome_client

    if not pathways:
        return

    options = {}
    for p in pathways:
        st_id = p.get("stId") or p.get("id") or ""
        es = reactome_client.translate_pathway_name(p.get("name", ""), st_id=st_id)
        options[f"{es} · {st_id}"] = p

    choice = st.selectbox(
        "Explorar una ruta en detalle:",
        list(options.keys()),
        key="pathway_detail_select",
    )
    p = options.get(choice)
    if not p:
        return

    st_id = p.get("stId") or p.get("id") or ""
    en = p.get("name", "")
    es = reactome_client.translate_pathway_name(en, st_id=st_id)
    found = p.get("entities_found", 0)
    total = p.get("entities_total", 0)
    fdr = p.get("fdr", 1.0)
    url = f"https://reactome.org/content/detail/{st_id}" if st_id else None

    st.markdown(
        f"**{es}**  \n"
        f"<span style='color:#6B7280'>{en} · "
        + (f"[{st_id}]({url})" if url else st_id)
        + f" · FDR {float(fdr):.2e} · cobertura {found}/{total}</span>",
        unsafe_allow_html=True,
    )
    # Plain-language explanation of what this pathway is (feedback).
    try:
        from app.core import descriptions as _desc

        pw_desc = _desc.describe_process(en) or _desc.describe_pathway(st_id)
        if pw_desc:
            st.caption(f"📖 {pw_desc}")
    except Exception:
        pass

    participants = set(p.get("participants") or [])
    measured = [a for a in activities if a.get("uniprot") in participants] if participants else []

    col_prot, col_mol = st.columns(2)
    with col_prot:
        st.markdown("**🧩 Proteínas de la ruta (Reactome)**")
        if participants:
            measured_u = {a.get("uniprot") for a in measured}
            lines = []
            for u in sorted(participants)[:20]:
                mark = "✔ medida" if u in measured_u else "— sin medición"
                lines.append(f"- `{u}` {mark}")
            st.markdown("\n".join(lines) + ("\n- …" if len(participants) > 20 else ""))
            st.caption("Pertenencia curada por Reactome. '✔ medida' = también tiene datos en ChEMBL.")
        else:
            st.caption("Participantes no disponibles para esta ruta.")
    with col_mol:
        st.markdown("**🎯 Moléculas medidas sobre esas proteínas (ChEMBL)**")
        if measured:
            best: dict[str, tuple[float, int]] = {}
            for a in measured:
                mol = a.get("chembl_mol")
                try:
                    pv = float(a.get("pchembl")) if a.get("pchembl") is not None else None
                except (TypeError, ValueError):
                    pv = None
                if not mol:
                    continue
                cur_best, cur_n = best.get(mol, (0.0, 0))
                best[mol] = (max(cur_best, pv or 0.0), cur_n + 1)
            for mol, (bp, n) in sorted(best.items(), key=lambda kv: kv[1][0], reverse=True)[:15]:
                st.markdown(f"- `{mol}` · pChEMBL máx {bp:.1f} · {n} medición(es)")
            st.caption("Medición cuantitativa de ChEMBL. No implica que regulen la ruta completa.")
        else:
            st.caption("Ninguna molécula del conjunto se midió sobre proteínas de esta ruta.")


def render_interactive_network(
    plant_name: str,
    compounds: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    state_key: str = "net_selected_node",
    max_molecules: int = 20,
    max_targets: int = 40,
) -> None:
    """Bidirectional, explorable Planta → Moléculas → Proteínas network (feedback 3.3).

    Exploration is driven by a node selector (robust across Streamlit versions and
    testable, unlike Plotly click events): pick ANY node — plant, molecule or protein —
    and the graph highlights its connections while a detail panel lists them, so a user
    can go molecule→proteins and protein→molecules without leaving the view. Every edge
    keeps its traceability (measurement type, relation, pChEMBL) in the detail panel, and
    unmeasured/derived relations are labelled as such. Node count is capped and a search
    box lets the user jump to a node by name/ID.
    """
    if not compounds or not activities:
        st.info("No hay suficientes interacciones medidas para construir la red.")
        return

    # --- Build the graph from measured data only (molecule↔protein edges are ChEMBL
    #     measurements; plant→molecule edges are reported occurrences). ---
    mol_name: dict[str, str] = {}
    for c in compounds:
        cid = c.get("chembl_id")
        if cid:
            mol_name[cid] = c.get("name") or c.get("nombre") or cid

    edges: dict[tuple[str, str], list[dict[str, Any]]] = {}
    mol_targets: dict[str, set[str]] = {}
    target_mols: dict[str, set[str]] = {}
    target_name: dict[str, str] = {}
    for a in activities:
        mol = a.get("chembl_mol")
        u = a.get("uniprot")
        if not mol or not u:
            continue
        target_name[u] = a.get("target") or a.get("target_pref_name") or u
        mol_targets.setdefault(mol, set()).add(u)
        target_mols.setdefault(u, set()).add(mol)
        edges.setdefault((mol, u), []).append(a)

    if not mol_targets:
        st.info("No hay aristas molécula–proteína medidas para esta planta.")
        return

    # Cap breadth deterministically: most-connected molecules and proteins first.
    top_mols = sorted(mol_targets, key=lambda m: (len(mol_targets[m]), m), reverse=True)[:max_molecules]
    top_targets = sorted(
        {u for m in top_mols for u in mol_targets[m]},
        key=lambda u: (len(target_mols.get(u, ())), u),
        reverse=True,
    )[:max_targets]
    top_targets_set = set(top_targets)

    # --- Easy selection: pick a node type, then a short dropdown of that type ---
    # (Writing a full molecule/protein name was too hard; this removes free typing.)
    kind_choice = st.radio(
        "Explorar por:", ["Molécula", "Proteína/Diana", "Planta"],
        horizontal=True, key=f"{state_key}_kind",
    )
    sel_kind, sel_id = "plant", None
    if kind_choice == "Molécula":
        opts = {f"{mol_name.get(m, m)} ({m})": m for m in top_mols}
        pick = st.selectbox("Molécula:", list(opts.keys()), key=f"{state_key}_mol")
        sel_kind, sel_id = "molecule", opts.get(pick)
    elif kind_choice == "Proteína/Diana":
        opts = {f"{target_name.get(u, u)} ({u})": u for u in top_targets}
        pick = st.selectbox("Proteína:", list(opts.keys()), key=f"{state_key}_tgt")
        sel_kind, sel_id = "target", opts.get(pick)

    # Click-to-focus also works: a click on a node selects it (on_select rerun).
    import plotly.graph_objects as _go

    plant_xy = (0.0, 0.5)
    mol_xy = {m: (1.0, (i + 1) / (len(top_mols) + 1)) for i, m in enumerate(top_mols)}
    tgt_xy = {u: (2.0, (j + 1) / (len(top_targets) + 1)) for j, u in enumerate(top_targets)}

    def _edge_active(m: str, u: str) -> bool:
        if sel_kind == "molecule":
            return m == sel_id
        if sel_kind == "target":
            return u == sel_id
        return True

    dim_x, dim_y, hot_x, hot_y = [], [], [], []
    for m in top_mols:
        mx, my = mol_xy[m]
        active = (sel_kind == "plant") or (sel_kind == "molecule" and m == sel_id)
        (hot_x if active else dim_x).extend([plant_xy[0], mx, None])
        (hot_y if active else dim_y).extend([plant_xy[1], my, None])
    for m in top_mols:
        for u in mol_targets.get(m, ()):
            if u not in tgt_xy:
                continue
            mx, my = mol_xy[m]; tx, ty = tgt_xy[u]
            (hot_x if _edge_active(m, u) else dim_x).extend([mx, tx, None])
            (hot_y if _edge_active(m, u) else dim_y).extend([my, ty, None])

    traces = [
        _go.Scatter(x=dim_x, y=dim_y, mode="lines",
                    line={"width": 0.8, "color": "rgba(120,120,120,0.15)"}, hoverinfo="none"),
        _go.Scatter(x=hot_x, y=hot_y, mode="lines",
                    line={"width": 1.8, "color": "rgba(214,110,6,0.55)"}, hoverinfo="none"),
    ]

    # Node traces carry customdata = f"{kind}:{id}" so a click maps back to a node.
    def _node_trace(coords, color, labels, sizes_fn, kind, highlight_id):
        ids = list(coords.keys())
        return _go.Scatter(
            x=[coords[i][0] for i in ids], y=[coords[i][1] for i in ids], mode="markers",
            customdata=[f"{kind}:{i}" for i in ids],
            marker={"size": [sizes_fn(i) for i in ids],
                    "color": [("#D55E00" if i == highlight_id else color) for i in ids],
                    "line": {"width": 1, "color": "#FFFFFF"}},
            hovertext=[f"{labels.get(i, i)} ({i})<br>👉 clic para explorar" for i in ids],
            hoverinfo="text",
        )

    traces.append(_go.Scatter(
        x=[plant_xy[0]], y=[plant_xy[1]], mode="markers+text", customdata=["plant:_"],
        marker={"size": 30, "color": "#1B4332", "line": {"width": 1.5, "color": "#FFF"}},
        text=[f"🌿 {plant_name}"], textposition="top center", hoverinfo="text"))
    traces.append(_node_trace(mol_xy, "#2D6A4F", mol_name,
                              lambda m: max(12, min(30, 10 + len(mol_targets.get(m, ())) // 2)),
                              "molecule", sel_id if sel_kind == "molecule" else None))
    traces.append(_node_trace(tgt_xy, "#0072B2", target_name,
                              lambda u: max(9, min(22, 7 + len(target_mols.get(u, ())))),
                              "target", sel_id if sel_kind == "target" else None))

    fig = _go.Figure(data=traces, layout=_go.Layout(
        title={"text": "<b>Red explorable: Planta ↔ Moléculas ↔ Proteínas</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        showlegend=False, hovermode="closest",
        margin={"b": 20, "l": 20, "r": 20, "t": 40},
        xaxis={"showgrid": False, "zeroline": False, "range": [-0.3, 2.3],
               "tickvals": [0, 1, 2], "ticktext": ["Planta", "Moléculas", "Proteínas"], "showticklabels": True},
        yaxis={"showgrid": False, "zeroline": False, "showticklabels": False},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=460,
    ))
    st.caption("Haz clic en un nodo para explorarlo, o usa los menús de arriba.")
    try:
        event = st.plotly_chart(fig, on_select="rerun", key=f"{state_key}_chart")
    except TypeError:
        event = None
        st.plotly_chart(fig)

    # If the user clicked a node, that selection wins over the dropdown.
    pts = []
    try:
        if event is not None:
            sel = getattr(event, "selection", None) or (event.get("selection") if isinstance(event, dict) else None)
            pts = (sel or {}).get("points", []) if sel else []
    except Exception:
        pts = []
    if pts:
        cd = pts[0].get("customdata")
        cd = cd[0] if isinstance(cd, (list, tuple)) else cd
        if isinstance(cd, str) and ":" in cd:
            k, _, i = cd.partition(":")
            if k in ("molecule", "target") and i:
                sel_kind, sel_id = k, i
            elif k == "plant":
                sel_kind, sel_id = "plant", None

    # --- Detail panel: bidirectional connections of the selected node ---
    _render_node_detail(sel_kind, sel_id, plant_name, mol_name, target_name,
                        mol_targets, target_mols, edges, top_targets_set, set(top_mols))


def _render_node_detail(sel_kind, sel_id, plant_name, mol_name, target_name,
                        mol_targets, target_mols, edges, top_targets_set, top_mols_set) -> None:
    """Shows the selected node's connections with full edge traceability (feedback 3.3)."""
    def _edge_lines(mol: str, u: str) -> str:
        acts = edges.get((mol, u), [])
        best = None
        for a in acts:
            p = a.get("pchembl")
            try:
                pv = float(p) if p is not None else None
            except (TypeError, ValueError):
                pv = None
            if pv is not None and (best is None or pv > best):
                best = pv
        types = sorted({(a.get("tipo") or a.get("standard_type") or "?") for a in acts})
        bp = f"pChEMBL máx {best:.1f}" if best is not None else "sin pChEMBL"
        return f"{', '.join(types)} · {bp} · {len(acts)} medición(es)"

    from app.core import descriptions as _desc

    if sel_kind == "molecule" and sel_id:
        targets = sorted(mol_targets.get(sel_id, ()))
        st.markdown(f"**🧪 {mol_name.get(sel_id, sel_id)} ({sel_id})** — {len(targets)} proteína(s) medidas")
        st.caption(
            "Molécula (compuesto químico). Las conexiones mostradas son proteínas humanas "
            "sobre las que se ha **medido** su actividad en ChEMBL."
        )
        for u in targets[:30]:
            fn = _desc.describe_target(u, target_name.get(u, ""))
            st.markdown(f"- 🎯 `{u}` {target_name.get(u, '')} — {_edge_lines(sel_id, u)}")
            if fn:
                st.caption(f"    ↳ {fn}")
    elif sel_kind == "target" and sel_id:
        mols = sorted(target_mols.get(sel_id, ()))
        st.markdown(f"**🎯 {target_name.get(sel_id, sel_id)} ({sel_id})** — {len(mols)} molécula(s) medidas")
        fn = _desc.describe_target(sel_id, target_name.get(sel_id, ""))
        if fn:
            st.info(f"🧬 **¿Qué es esta proteína?** {fn}")
        st.caption(
            "Proteína/diana humana. Las conexiones mostradas son moléculas cuya actividad "
            "sobre ella se ha **medido** en ChEMBL."
        )
        for m in mols[:30]:
            st.markdown(f"- 🧪 `{m}` {mol_name.get(m, '')} — {_edge_lines(m, sel_id)}")
    else:
        st.markdown(f"**🌿 {plant_name}** — {len(top_mols_set)} molécula(s) mostradas")
        st.caption(
            "Aristas planta→molécula: **ocurrencia reportada** (LOTUS/COCONUT), no una "
            "medición. Seleccione una molécula o proteína para ver sus conexiones medidas."
        )


def render_molecule_potency(
    compounds: list[dict[str, Any]],
    mol_names: Optional[dict[str, str]] = None,
    max_molecules: int = 25,
) -> None:
    """Potency chart for Protein/Process mode: MOLECULES on the y-axis (feedback).

    In these modes the data is many molecules measured against one/few targets, so the
    useful question is "which molecules are most potent", not "which target" (the old
    target-grouped dot plot showed every point under '?' because these rows carry no
    target name). One marker per measurement; IC50 vs Ki distinguished by colour;
    censored relations hollow; reference line at pChEMBL 6.
    """
    if not compounds:
        st.info("No hay moléculas activas para graficar.")
        return

    mol_names = mol_names or {}
    # Best pChEMBL per molecule to order the axis; keep all measurements as points.
    best: dict[str, float] = {}
    for c in compounds:
        mol = c.get("chembl_mol")
        try:
            p = float(c.get("pchembl")) if c.get("pchembl") is not None else None
        except (TypeError, ValueError):
            p = None
        if mol and p is not None:
            best[mol] = max(best.get(mol, 0.0), p)
    if not best:
        st.info("Las moléculas activas no tienen valores pChEMBL para graficar.")
        return
    order = [m for m, _ in sorted(best.items(), key=lambda kv: kv[1])][-max_molecules:]
    order_set = set(order)

    def _label(mol: str) -> str:
        nm = mol_names.get(mol)
        return f"{nm} ({mol})" if nm and nm != mol else mol

    fig = go.Figure()
    series = {
        "IC50 (=)": ("#0072B2", False), "Ki (=)": ("#009E73", False),
        "IC50 (censurado)": ("#0072B2", True), "Ki (censurado)": ("#009E73", True),
    }
    buckets: dict[str, tuple[list, list, list]] = {k: ([], [], []) for k in series}
    for c in compounds:
        mol = c.get("chembl_mol")
        if mol not in order_set:
            continue
        try:
            p = float(c.get("pchembl")) if c.get("pchembl") is not None else None
        except (TypeError, ValueError):
            p = None
        if p is None:
            continue
        typ = (c.get("tipo") or c.get("standard_type") or "IC50").upper()
        typ = "Ki" if typ == "KI" else "IC50"
        rel = c.get("relacion") or c.get("standard_relation", "=")
        censored = rel != "="
        key = f"{typ} ({'censurado' if censored else '='})"
        xs, ys, hov = buckets[key]
        xs.append(p); ys.append(_label(mol))
        hov.append(f"{_label(mol)}<br>{typ} {rel} pChEMBL {p:.2f}")

    for key, (color, hollow) in series.items():
        xs, ys, hov = buckets[key]
        if not xs:
            continue
        marker = {"size": 9, "line": {"width": 1.2, "color": color}}
        if hollow:
            marker["color"] = "rgba(0,0,0,0)"
        else:
            marker["color"] = color
            marker["line"] = {"width": 1, "color": "#FFFFFF"}
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=key,
                                 marker=marker, hovertext=hov, hoverinfo="text"))

    fig.add_vline(x=6.0, line_dash="dash", line_color="#D55E00",
                  annotation_text="pChEMBL 6 (1 µM)", annotation_position="top")
    fig.update_layout(
        title={"text": "<b>Potencia de las moléculas activas (una marca por medición)</b>",
               "font": {"size": 15, "color": "#1B4332"}, "x": 0.5, "xanchor": "center"},
        xaxis_title="pChEMBL (mayor = más potente)", yaxis_title="",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 20, "r": 20, "t": 60, "b": 40},
        height=max(340, 20 * len(order) + 120),
        legend={"orientation": "h", "y": -0.12},
    )
    st.plotly_chart(fig)
    st.caption(
        "Cada punto es una medición individual (no se promedian réplicas). IC50 y Ki se "
        "muestran por separado porque no son intercambiables; los marcadores huecos son "
        "relaciones censuradas (> o <)."
    )
