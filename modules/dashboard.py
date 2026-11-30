"""Tablero de inicio: indicadores, gráficos, requisitos críticos y acciones pendientes."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import action_plan as ap
from . import constants as C
from . import ui_common as ui
from .bundle import load_bundle
from .database import Database
from .metrics import chapter_ranking, critical_requirements, fmt_date, fmt_pct

STATE_KEYS = [(C.CUMPLE, "cumple"), (C.PARCIAL, "parcial"), (C.NO_CUMPLE, "no_cumple"),
              (C.NO_APLICA, "no_aplica"), (C.PENDIENTE, "pendiente")]


# ---------------------------------------------------------------------------
# Gráficos (funciones puras: reciben datos, devuelven figuras)
# ---------------------------------------------------------------------------
def _short(cap: str) -> str:
    return cap if len(cap) <= 28 else cap[:27] + "…"


def fig_pie(kpis: dict) -> go.Figure:
    labels = [s for s, k in STATE_KEYS if kpis[k] > 0]
    values = [kpis[k] for s, k in STATE_KEYS if kpis[k] > 0]
    fig = go.Figure(go.Pie(labels=labels, values=values, hole=0.45, sort=False,
                           marker={"colors": [C.ESTADO_COLOR[s] for s in labels]}, textinfo="value+percent"))
    fig.update_layout(title="Distribución de requisitos por estado", height=340, margin={"t": 50, "b": 10, "l": 10, "r": 10})
    return fig


def fig_gauge(pct: float | None, title: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=pct if pct is not None else 0, number={"suffix": " %", "valueformat": ".1f"},
        title={"text": title}, gauge={"axis": {"range": [0, 100]}, "bar": {"color": C.COLOR_VERDE},
                                       "steps": [{"range": [0, 100], "color": C.COLOR_GRIS_CLARO}]}))
    fig.update_layout(height=260, margin={"t": 60, "b": 10, "l": 20, "r": 20})
    return fig


def fig_chapters_stacked(stats: list[dict]) -> go.Figure:
    fig = go.Figure()
    caps = [_short(s["capitulo"]) for s in stats]
    for estado, key in STATE_KEYS:
        fig.add_trace(go.Bar(name=estado, x=caps, y=[s[key] for s in stats], marker_color=C.ESTADO_COLOR[estado]))
    fig.update_layout(barmode="stack", title="Requisitos por capítulo y estado", height=380,
                      yaxis_title="N.º de requisitos", legend={"orientation": "h", "y": -0.3},
                      margin={"t": 50, "b": 10, "l": 10, "r": 10})
    return fig


def fig_compliance_vs_noncompliance(stats: list[dict]) -> go.Figure:
    caps = [_short(s["capitulo"]) for s in stats]
    fig = go.Figure()
    for name, key, color in [("% Cumple", "pct_cumplimiento", C.ESTADO_COLOR[C.CUMPLE]),
                             ("% Parcial", "pct_parcial", C.ESTADO_COLOR[C.PARCIAL]),
                             ("% No cumple", "pct_incumplimiento", C.ESTADO_COLOR[C.NO_CUMPLE])]:
        fig.add_trace(go.Bar(name=name, x=caps, y=[s[key] or 0 for s in stats], marker_color=color))
    fig.update_layout(barmode="group", title="Cumplimiento e incumplimiento por capítulo (sobre evaluados)",
                      yaxis={"title": "%", "range": [0, 100]}, height=380, legend={"orientation": "h", "y": -0.3},
                      margin={"t": 50, "b": 10, "l": 10, "r": 10})
    return fig


def fig_ranking(stats: list[dict]) -> go.Figure:
    ranked = chapter_ranking(stats)[:10]
    fig = go.Figure()
    if ranked:
        fig.add_trace(go.Bar(y=[_short(s["capitulo"]) for s in ranked][::-1], x=[s["deficiencias"] for s in ranked][::-1],
                             orientation="h", marker_color=C.ESTADO_COLOR[C.NO_CUMPLE],
                             text=[s["deficiencias"] for s in ranked][::-1], textposition="auto"))
    fig.update_layout(title="Ranking de capítulos con mayores deficiencias (No cumple + Parcial)", height=340,
                      xaxis_title="N.º de requisitos con deficiencia", margin={"t": 50, "b": 10, "l": 10, "r": 10})
    return fig


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int | None) -> None:
    ui.banner(C.APP_NAME, "Evaluación, control y análisis del cumplimiento de los requisitos de la ISO 14001")
    if not eval_id:
        st.info("Cree su primera evaluación en «Datos de la organización» o cargue los datos de demostración en "
                "«Configuración y copias de seguridad».")
        return
    ev = db.get_evaluation(eval_id)
    b1, b2, b3 = st.columns([3, 2, 2])
    b1.markdown(f"### {ev['razon_social'] or '(Organización sin nombre)'}" + ("  \n*DATOS DE DEMOSTRACIÓN – FICTICIOS*" if ev["es_demo"] else ""))
    b2.markdown(f"**Versión ISO:** {ev['norma']}  \n**Evaluación:** {ev['nombre']}")
    b3.markdown(f"**Fecha de evaluación:** {fmt_date(ev['fecha_evaluacion']) or '—'}  \n**Evaluador:** {ev['evaluador'] or '—'}")

    peso = st.slider("Peso del cumplimiento parcial en el avance ponderado (0 = no suma, 1 = suma como cumplido)",
                     0.0, 1.0, float(ev["peso_parcial"]), 0.05, key=f"peso_{eval_id}")
    if round(peso, 2) != round(float(ev["peso_parcial"]), 2):
        db.update_evaluation(eval_id, {"peso_parcial": round(peso, 2)})
        ui.rerun()

    data = load_bundle(db, eval_id)
    k, stats = data["kpis"], data["chapter_stats"]
    if k["total"] == 0:
        st.warning("La matriz no tiene requisitos. Use «Matriz de cumplimiento documentario» para cargarlos desde el catálogo.")
        return

    g1, g2, g3 = st.columns([2, 1, 1])
    with g1:
        ui.wide_plotly(fig_gauge(k["pct_cumplimiento"], "Cumplimiento estricto (cumple / aplicables evaluados)"))
    with g2:
        ui.kpi_card("Avance ponderado", fmt_pct(k["pct_ponderado"]), C.COLOR_AZUL_OSCURO)
        st.write("")
        ui.kpi_card("Avance de la evaluación", fmt_pct(k["pct_avance_evaluacion"]), "#2F80ED")
    with g3:
        ui.kpi_card("Incumplimiento", fmt_pct(k["pct_incumplimiento"]), C.ESTADO_COLOR[C.NO_CUMPLE])
        st.write("")
        ui.kpi_card("Cumplimiento parcial", fmt_pct(k["pct_parcial"]), C.ESTADO_COLOR[C.PARCIAL])
    if k["evaluados"] == 0:
        st.info("Aún no hay requisitos evaluados: los porcentajes se mostrarán como N/D hasta evaluar al menos uno.")

    cols = st.columns(7)
    for col, (label, key, color) in zip(cols, [
            ("Registrados", "total", None), ("Aplicables", "aplicables", None), ("Cumplen", "cumple", C.ESTADO_COLOR[C.CUMPLE]),
            ("Parciales", "parcial", C.ESTADO_COLOR[C.PARCIAL]), ("No cumplen", "no_cumple", C.ESTADO_COLOR[C.NO_CUMPLE]),
            ("No aplican", "no_aplica", C.ESTADO_COLOR[C.NO_APLICA]), ("Pendientes", "pendiente", C.ESTADO_COLOR[C.PENDIENTE])]):
        with col:
            ui.kpi_card(label, k[key], color)
    st.write("")
    cols = st.columns(6)
    for col, (label, key, color) in zip(cols, [
            ("Documentos faltantes", "docs_faltantes", "#F2C94C"), ("Documentos desactualizados", "docs_desactualizados", C.VIG_COLOR[C.VIG_VENCIDO]),
            ("Documentos vigentes", "docs_vigentes", C.VIG_COLOR[C.VIG_VIGENTE]), ("Pend. de aprobación", "docs_pend_aprobacion", C.VIG_COLOR[C.VIG_PEND_APROB]),
            ("Brechas abiertas", "brechas_abiertas", "#F2C94C"), ("Acciones vencidas", "brechas_vencidas", C.ESTADO_COLOR[C.NO_CUMPLE])]):
        with col:
            ui.kpi_card(label, k[key], color)

    st.write("")
    if stats:
        c1, c2 = st.columns(2)
        with c1:
            ui.wide_plotly(fig_pie(k))
        with c2:
            ui.wide_plotly(fig_chapters_stacked(stats))
        c3, c4 = st.columns(2)
        with c3:
            ui.wide_plotly(fig_compliance_vs_noncompliance(stats))
        with c4:
            ui.wide_plotly(fig_ranking(stats))

    st.markdown("### Requisitos críticos")
    st.caption("Requisitos **NO CUMPLE** que exigen información documentada obligatoria.")
    crit = critical_requirements(data["matrix"])
    if not crit:
        st.success("No hay requisitos críticos registrados.")
    else:
        ui.wide_dataframe(pd.DataFrame([{"Numeral": r["numeral"], "Requisito": r["requisito"], "Tipo de información": r["tipo_info"],
                                         "Brecha identificada": r["brecha"], "Responsable de acción": r["responsable_accion"],
                                         "Fecha límite": fmt_date(r["fecha_limite"])} for r in crit]))

    st.markdown("### Acciones pendientes")
    todo = ap.pending_and_overdue(data["gaps"])
    if not todo:
        st.success("No hay acciones pendientes registradas.")
    else:
        df = pd.DataFrame([{"Código": g["codigo"], "Numeral": g["numeral"], "Descripción": g["descripcion"], "Prioridad": g["prioridad"],
                            "Responsable": g["responsable"], "Vencimiento": fmt_date(g["fecha_vencimiento"]), "Estado": g["estado"],
                            "Situación": ap.situation(g, data["today"])} for g in todo[:15]])
        ui.wide_dataframe(ui.style_by_color(df, "Situación", {"VENCIDA": "#D64545", "En plazo": "#2E9E4F"}))
        if len(todo) > 15:
            st.caption(f"Se muestran 15 de {len(todo)} acciones abiertas. Vea el listado completo en «Brechas y plan de acción».")
