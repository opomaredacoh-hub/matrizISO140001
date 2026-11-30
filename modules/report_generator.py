"""Generación automática del informe técnico de cumplimiento documentario (PDF, Word y Excel).

Diseño: ``build_blocks`` convierte los datos de la evaluación en una lista de bloques neutrales (títulos,
párrafos, tablas, imágenes) y dos renderizadores los dibujan en PDF (ReportLab) o Word (python-docx).
Todo el texto analítico (resultados, conclusiones, recomendaciones) se redacta con reglas condicionadas a los
datos reales: si un dato no existe, el informe lo declara; no se inventan cifras ni hallazgos.
"""
from __future__ import annotations

import io
import re
import struct
from datetime import datetime
from xml.sax.saxutils import escape

import streamlit as st
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from . import constants as C
from . import excel_io
from . import ui_common as ui
from .bundle import load_bundle
from .database import Database
from .metrics import (chapter_ranking, critical_requirements, fmt_date, fmt_pct, gap_is_open, gap_is_overdue,
                      missing_documents, numeral_key, requires_document, status_of)
from .security import fmt_size

GREEN_DARK = colors.HexColor(C.COLOR_VERDE_OSCURO)
GREEN = colors.HexColor(C.COLOR_VERDE)
GREEN_LIGHT = colors.HexColor(C.COLOR_VERDE_CLARO)
GRAY_LIGHT = colors.HexColor(C.COLOR_GRIS_CLARO)
BLUE_DARK = colors.HexColor(C.COLOR_AZUL_OSCURO)

NO_REG = "No registrado"


# ---------------------------------------------------------------------------
# Contexto
# ---------------------------------------------------------------------------
def build_context(db: Database, eval_id: int) -> dict:
    ctx = load_bundle(db, eval_id)
    ctx["generated_at"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    ctx["missing_docs"] = missing_documents(ctx["matrix"], ctx["docs"])
    cat = db.select("catalog", {"norma": ctx["evaluation"]["norma"]})
    ctx["catalog_pending"] = sum(1 for c in cat if c["validacion"] != "Validado" and c["tipo_info"] != C.T_INFORMATIVO)
    labels = {"matrix": {r["id"]: f"Requisito {r['numeral']}" for r in ctx["matrix"]},
              "document": {d["id"]: f"Documento {d['codigo']}" for d in ctx["docs"]},
              "legal": {l["id"]: f"Obligación legal: {l['norma_legal']}" for l in ctx["legal"]},
              "gap": {g["id"]: f"Brecha {g['codigo']}" for g in ctx["gaps"]}}
    ctx["attachments"] = [{**a, "origen": labels.get(a["owner_type"], {}).get(a["owner_id"], a["owner_type"])}
                          for a in db.list_attachments(evaluation_id=eval_id)]
    return ctx


def _v(x, default: str = NO_REG) -> str:
    x = str(x).strip() if x is not None else ""
    return x if x else default


def _short(text, n: int = 420) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _period(ev: dict) -> str:
    a, b = fmt_date(ev.get("periodo_inicio")), fmt_date(ev.get("periodo_fin"))
    return f"{a} a {b}" if a and b else (a or b or NO_REG)


# ---------------------------------------------------------------------------
# Redacción automática (solo con datos reales)
# ---------------------------------------------------------------------------
def narrative(ctx: dict) -> dict:
    ev, k, stats = ctx["evaluation"], ctx["kpis"], ctx["chapter_stats"]
    org = _v(ev["razon_social"], "la organización evaluada")
    n: dict[str, list[str]] = {}
    n["introduccion"] = [
        f"El presente informe documenta la evaluación del cumplimiento documentario del Sistema de Gestión Ambiental (SGA) de "
        f"{org} frente a los requisitos de la norma {ev['norma']}. La evaluación fue registrada por {_v(ev['evaluador'])} "
        f"con fecha {fmt_date(ev['fecha_evaluacion']) or NO_REG} y corresponde al periodo {_period(ev)}.",
        "El informe se genera automáticamente a partir de los datos ingresados en el sistema (matriz de cumplimiento, "
        "registro documentario, matriz legal y plan de acción). No se han incorporado datos que no hayan sido registrados "
        "por el evaluador.",
    ]
    n["objetivo"] = [
        "Evaluar el grado de cumplimiento de los requisitos de la norma, identificando para cada uno la información "
        "documentada exigida, los documentos existentes, su vigencia y las evidencias de implementación; detectar las brechas "
        "documentarias y proponer acciones para cerrarlas."
    ]
    n["alcance"] = [
        f"Alcance del SGA declarado por la organización: {_v(ev['alcance_sga'])}",
        f"La evaluación abarcó {k['total']} requisito(s) registrado(s) en la matriz, de los cuales {k['aplicables']} son aplicables. "
        f"Periodo evaluado: {_period(ev)}. Procesos principales declarados: {_v(ev['procesos_principales'])}",
    ]
    ref = [f"Norma de referencia: {ev['norma']} – Sistemas de gestión ambiental. Requisitos con orientación para su uso. "
           "Los requisitos se presentan como resúmenes técnicos y paráfrasis con su numeral de referencia; no reproducen ni "
           "sustituyen el texto de la norma."]
    if ctx["catalog_pending"]:
        ref.append(f"{ctx['catalog_pending']} requisito(s) del catálogo utilizado permanecen marcados como «Pendiente de "
                   "validación» contra la copia oficial de la norma; la numeración y el contenido deben cotejarse antes de "
                   "usar este informe con fines de certificación.")
    else:
        ref.append("Todos los requisitos del catálogo utilizado fueron marcados como validados por el usuario.")
    n["referencia"] = ref
    w = k["peso_parcial"]
    n["metodologia"] = [
        "1) Se cargó el catálogo de requisitos de la edición seleccionada y se registraron los datos de la organización.",
        "2) Para cada requisito el evaluador determinó la aplicabilidad, registró el documento existente (código, versión, "
        "fecha de aprobación, responsable y ubicación), describió o adjuntó la evidencia y asignó un estado de cumplimiento.",
        "3) Un requisito solo se marca CUMPLE si existe evidencia de implementación verificada y, cuando la norma exige "
        "información documentada, si el documento existe, está vigente y es pertinente. La mera existencia de un documento no "
        "implica cumplimiento. NO APLICA exige justificación escrita.",
        "4) Los capítulos informativos (1 a 3) se muestran en la matriz, pero no entran en los indicadores.",
        "5) Indicador principal – Cumplimiento estricto = requisitos CUMPLE / requisitos aplicables evaluados x 100. Los "
        "NO APLICA se excluyen del denominador y los PENDIENTES se informan por separado; no se cuentan como cumplidos.",
        f"6) Avance ponderado = (CUMPLE + {w:.2f} x CUMPLE PARCIALMENTE) / requisitos aplicables evaluados x 100. El peso del "
        "cumplimiento parcial lo define el evaluador.",
        "7) Un documento está vencido cuando su fecha de próxima revisión ya pasó; próximo a vencer cuando faltan "
        f"{C.DIAS_ALERTA_VENCIMIENTO} días o menos; pendiente de aprobación si no tiene fecha de aprobación. Se considera "
        "faltante el documento exigido por la norma (información documentada obligatoria) que no está declarado en la matriz ni "
        "registrado con ese numeral.",
    ]

    # ---- análisis ----
    a: list[str] = []
    if k["evaluados"] == 0:
        a.append(f"No se evaluó ningún requisito aplicable (hay {k['pendiente']} pendiente(s)); por ello no es posible calcular "
                 "porcentajes de cumplimiento.")
    else:
        a.append(f"De {k['total']} requisitos registrados, {k['aplicables']} son aplicables y {k['no_aplica']} no aplican. Se evaluaron "
                 f"{k['evaluados']} requisitos aplicables: {k['cumple']} cumplen ({fmt_pct(k['pct_cumplimiento'])}), "
                 f"{k['parcial']} cumplen parcialmente ({fmt_pct(k['pct_parcial'])}) y {k['no_cumple']} no cumplen "
                 f"({fmt_pct(k['pct_incumplimiento'])}). El avance ponderado es {fmt_pct(k['pct_ponderado'])}.")
    if k["pendiente"]:
        a.append(f"Quedan {k['pendiente']} requisito(s) pendiente(s) de evaluación ({fmt_pct(100.0 * k['pendiente'] / k['aplicables'] if k['aplicables'] else None)} "
                 "de los aplicables); los resultados son parciales mientras no se completen.")
    ranking = chapter_ranking(stats)
    if ranking:
        top = ranking[:3]
        a.append("Capítulos con mayor número de deficiencias (No cumple + Parcial): " + "; ".join(
            f"{s['capitulo']} ({s['deficiencias']})" for s in top) + ".")
    elif k["evaluados"]:
        a.append("No se registran deficiencias (parciales o incumplimientos) en ningún capítulo evaluado.")
    crit = critical_requirements(ctx["matrix"])
    if crit:
        a.append(f"{len(crit)} requisito(s) NO CUMPLE exigen información documentada obligatoria (críticos): "
                 + ", ".join(r["numeral"] for r in crit) + ".")
    a.append(f"Documentos: {k['docs_registrados']} registrado(s); {k['docs_vigentes']} vigente(s) (incluye {k['docs_proximos']} próximo(s) a vencer), "
             f"{k['docs_desactualizados']} vencido(s), {k['docs_pend_aprobacion']} pendiente(s) de aprobación y "
             f"{k['docs_faltantes']} requisito(s) con información documentada exigida sin documento asociado.")
    if k["brechas_total"]:
        a.append(f"Brechas: {k['brechas_total']} registrada(s); {k['brechas_abiertas']} abierta(s), de las cuales {k['brechas_vencidas']} "
                 f"están vencidas; {k['brechas_cerradas']} cerrada(s).")
    else:
        a.append("No hay brechas registradas en el plan de acción.")
    if k["legal_total"]:
        a.append(f"Requisitos legales: {k['legal_total']} obligación(es) registrada(s); {k['legal_cumple']} cumple(n), {k['legal_parcial']} parcial(es), "
                 f"{k['legal_no_cumple']} no cumple(n), {k['legal_pendiente']} pendiente(s) (cumplimiento legal: {fmt_pct(k['legal_pct_cumplimiento'])}).")
    n["analisis"] = a

    # ---- conclusiones ----
    c: list[str] = []
    if k["evaluados"]:
        c.append(f"El cumplimiento estricto de los requisitos aplicables evaluados es {fmt_pct(k['pct_cumplimiento'])} "
                 f"({k['cumple']} de {k['evaluados']}); el incumplimiento es {fmt_pct(k['pct_incumplimiento'])} y el cumplimiento parcial "
                 f"{fmt_pct(k['pct_parcial'])}.")
    else:
        c.append("No es posible concluir sobre el nivel de cumplimiento porque no se evaluó ningún requisito aplicable.")
    if k["pendiente"]:
        c.append(f"La evaluación está incompleta: {k['pendiente']} requisito(s) aplicable(s) siguen pendientes, por lo que los resultados no "
                 "deben interpretarse como el estado final del sistema.")
    elif k["aplicables"]:
        c.append("Todos los requisitos aplicables fueron evaluados.")
    if k["docs_faltantes"] or k["docs_desactualizados"] or k["docs_pend_aprobacion"]:
        parts = []
        if k["docs_faltantes"]:
            parts.append(f"{k['docs_faltantes']} requisito(s) sin el documento exigido")
        if k["docs_desactualizados"]:
            parts.append(f"{k['docs_desactualizados']} documento(s) vencido(s)")
        if k["docs_pend_aprobacion"]:
            parts.append(f"{k['docs_pend_aprobacion']} documento(s) sin aprobar")
        c.append("Se identificaron deficiencias en la información documentada: " + "; ".join(parts) + ".")
    elif k["docs_registrados"]:
        c.append("No se identificaron documentos faltantes, vencidos ni pendientes de aprobación con los datos registrados.")
    if k["brechas_abiertas"]:
        c.append(f"Existen {k['brechas_abiertas']} brecha(s) abierta(s) en el plan de acción" +
                 (f", {k['brechas_vencidas']} de ellas vencida(s)." if k["brechas_vencidas"] else "."))
    if ctx["catalog_pending"]:
        c.append("El catálogo normativo utilizado contiene requisitos pendientes de validación contra la norma oficial; las conclusiones "
                 "son válidas respecto de ese catálogo.")
    c.append("Este informe corresponde a una evaluación documentaria y no equivale a una auditoría de certificación.")
    n["conclusiones"] = c

    # ---- recomendaciones ----
    r: list[str] = []
    if k["pendiente"]:
        r.append(f"Completar la evaluación de los {k['pendiente']} requisito(s) pendiente(s) para obtener un resultado definitivo.")
    if k["no_cumple"]:
        r.append(f"Priorizar el cierre de los {k['no_cumple']} requisito(s) que no cumplen, comenzando por los críticos"
                 + (f" ({', '.join(x['numeral'] for x in crit)})." if crit else "."))
    if k["parcial"]:
        r.append(f"Subsanar las deficiencias de los {k['parcial']} requisito(s) con cumplimiento parcial y registrar la evidencia de implementación.")
    if k["docs_faltantes"]:
        r.append("Elaborar, aprobar y registrar los documentos exigidos que faltan (ver sección «Documentos faltantes»).")
    if k["docs_desactualizados"]:
        r.append("Revisar y actualizar los documentos vencidos y registrar su nueva fecha de próxima revisión.")
    if k["docs_proximos"]:
        r.append("Programar la revisión de los documentos próximos a vencer.")
    if k["docs_pend_aprobacion"]:
        r.append("Aprobar formalmente los documentos pendientes de aprobación y registrar la fecha.")
    if k["brechas_vencidas"]:
        r.append("Replanificar o ejecutar las acciones vencidas y registrar responsables y nuevas fechas.")
    if k["no_cumple"] + k["parcial"] > 0 and k["brechas_total"] == 0:
        r.append("Generar y documentar el plan de acción (módulo «Brechas y plan de acción») para los incumplimientos detectados.")
    if k["no_aplica"]:
        r.append("Revisar periódicamente las justificaciones de los requisitos NO APLICA, en especial ante cambios en el alcance.")
    if ctx["catalog_pending"]:
        r.append("Validar el catálogo de requisitos contra una copia legítima de la norma y marcar cada requisito como «Validado».")
    if not r:
        r.append("Mantener los controles actuales y repetir la evaluación a intervalos planificados, en particular ante cambios en el alcance, procesos o requisitos legales.")
    n["recomendaciones"] = r
    return n


# ---------------------------------------------------------------------------
# Gráficos (matplotlib)
# ---------------------------------------------------------------------------
def _png_aspect(png: bytes) -> float:
    w, h = struct.unpack(">II", png[16:24])
    return w / h


def make_charts(ctx: dict) -> dict[str, tuple[bytes, float]]:
    import textwrap
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    k, stats = ctx["kpis"], ctx["chapter_stats"]
    states = [(C.CUMPLE, "cumple"), (C.PARCIAL, "parcial"), (C.NO_CUMPLE, "no_cumple"), (C.NO_APLICA, "no_aplica"),
              (C.PENDIENTE, "pendiente")]
    charts: dict[str, tuple[bytes, float]] = {}

    def to_png(fig) -> tuple[bytes, float]:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=170, bbox_inches="tight")
        plt.close(fig)
        data = buf.getvalue()
        return data, _png_aspect(data)

    vals = [(s, k[key]) for s, key in states if k[key] > 0]
    if vals:
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        ax.pie([v for _, v in vals], colors=[C.ESTADO_COLOR[s] for s, _ in vals], startangle=90, counterclock=False,
               wedgeprops={"width": 0.45, "edgecolor": "white"},
               autopct=lambda p: f"{p:.0f}%" if p >= 5 else "", pctdistance=0.78, textprops={"color": "white", "fontsize": 8})
        ax.legend([f"{s} ({v})" for s, v in vals], loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False, fontsize=8)
        ax.set_title("Distribución de requisitos por estado", fontsize=10, color=C.COLOR_VERDE_OSCURO)
        charts["pie"] = to_png(fig)
    if stats:
        caps = ["\n".join(textwrap.wrap(s["capitulo"], 16)) for s in stats]
        x = range(len(stats))
        fig, ax = plt.subplots(figsize=(7.2, 3.6))
        bottom = [0] * len(stats)
        for s, key in states:
            ys = [st_[key] for st_ in stats]
            ax.bar(x, ys, bottom=bottom, color=C.ESTADO_COLOR[s], label=s, width=0.65)
            bottom = [b + y for b, y in zip(bottom, ys)]
        ax.set_xticks(list(x))
        ax.set_xticklabels(caps, fontsize=6.5)
        ax.set_ylabel("N.º de requisitos", fontsize=8)
        ax.set_title("Requisitos por capítulo y estado", fontsize=10, color=C.COLOR_VERDE_OSCURO)
        ax.legend(fontsize=6.5, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.28), frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        charts["stacked"] = to_png(fig)
        if k["evaluados"]:
            fig, ax = plt.subplots(figsize=(7.2, 3.4))
            w = 0.27
            for i, (name, key, col) in enumerate([("% Cumple", "pct_cumplimiento", C.ESTADO_COLOR[C.CUMPLE]),
                                                  ("% Parcial", "pct_parcial", C.ESTADO_COLOR[C.PARCIAL]),
                                                  ("% No cumple", "pct_incumplimiento", C.ESTADO_COLOR[C.NO_CUMPLE])]):
                ax.bar([j + (i - 1) * w for j in x], [st_[key] or 0 for st_ in stats], w, color=col, label=name)
            ax.set_xticks(list(x))
            ax.set_xticklabels(caps, fontsize=6.5)
            ax.set_ylim(0, 100)
            ax.set_ylabel("% sobre evaluados", fontsize=8)
            ax.set_title("Cumplimiento e incumplimiento por capítulo", fontsize=10, color=C.COLOR_VERDE_OSCURO)
            ax.legend(fontsize=7, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.28), frameon=False)
            ax.spines[["top", "right"]].set_visible(False)
            charts["pct"] = to_png(fig)
        ranked = chapter_ranking(stats)[:8]
        if ranked:
            fig, ax = plt.subplots(figsize=(7.0, 0.55 * len(ranked) + 1.2))
            labels = ["\n".join(textwrap.wrap(s["capitulo"], 34)) for s in ranked][::-1]
            vals_ = [s["deficiencias"] for s in ranked][::-1]
            ax.barh(labels, vals_, color=C.ESTADO_COLOR[C.NO_CUMPLE])
            for i, v in enumerate(vals_):
                ax.text(v + 0.05, i, str(v), va="center", fontsize=8)
            ax.set_xlabel("Requisitos con deficiencia (No cumple + Parcial)", fontsize=8)
            ax.tick_params(axis="y", labelsize=7)
            ax.set_title("Ranking de capítulos con mayores deficiencias", fontsize=10, color=C.COLOR_VERDE_OSCURO)
            ax.spines[["top", "right"]].set_visible(False)
            charts["ranking"] = to_png(fig)
    return charts


# ---------------------------------------------------------------------------
# Bloques del informe
# ---------------------------------------------------------------------------
def _tbl(headers, rows, widths, status_col=None, color_map=None, font=7.5):
    return ("table", {"headers": headers, "rows": rows, "widths": widths, "status_col": status_col,
                      "color_map": color_map or C.ESTADO_COLOR, "font": font})


def _kv(rows):
    return ("table", {"headers": None, "rows": rows, "widths": [1.2, 3.8], "status_col": None, "color_map": {}, "font": 8.5})


def _gap_situation(g, today) -> str:
    if not gap_is_open(g):
        return "Finalizada"
    return "VENCIDA" if gap_is_overdue(g, today) else "En plazo"


def build_blocks(ctx: dict, charts: dict) -> list[tuple]:
    ev, k, rows, docs, gaps, legal = (ctx[x] for x in ("evaluation", "kpis", "matrix", "docs", "gaps", "legal"))
    stats, today = ctx["chapter_stats"], ctx["today"]
    nar = narrative(ctx)
    ev_rows = [r for r in rows if not r.get("informativo")]
    B: list[tuple] = []

    def sec(title, paragraphs=()):
        B.append(("h1", title))
        for p in paragraphs:
            B.append(("p", p))

    B.append(("h1", "Datos generales de la organización"))
    B.append(_kv([
        ["Razón social", _v(ev["razon_social"])], ["RUC", _v(ev["ruc"])], ["Nombre comercial", _v(ev["nombre_comercial"])],
        ["Sector económico", _v(ev["sector"])], ["Actividad económica", _v(ev["actividad"])],
        ["Ubicación", _v(ev["ubicacion"])], ["Dirección", _v(ev["direccion"])],
        ["N.º de trabajadores", str(ev["num_trabajadores"]) if ev["num_trabajadores"] else NO_REG],
        ["Procesos principales", _v(ev["procesos_principales"])], ["Alcance del SGA", _v(ev["alcance_sga"])],
        ["Responsable del SGA", _v(ev["responsable_sga"])], ["Evaluador / auditor", _v(ev["evaluador"])],
        ["Fecha de evaluación", fmt_date(ev["fecha_evaluacion"]) or NO_REG], ["Periodo de evaluación", _period(ev)],
        ["Versión de la norma", ev["norma"]],
    ]))
    sec("Introducción", nar["introduccion"])
    sec("Objetivo de la evaluación", nar["objetivo"])
    sec("Alcance de la evaluación", nar["alcance"])
    sec("Referencia normativa", nar["referencia"])
    sec("Metodología de evaluación", nar["metodologia"])

    sec("Criterios de cumplimiento")
    B.append(_tbl(["Estado", "Criterio"], [[s, C.ESTADO_DEFINICION[s]] for s in C.ESTADOS], [1.4, 4.0], status_col=0))
    B.append(("p", "Tipos de información documentada considerados:"))
    B.append(("bullets", [f"{t}: {C.TIPO_INFO_AYUDA[t]}" for t in C.TIPOS_INFO]))

    sec("Resultados generales")
    B.append(_tbl(["Indicador", "Cantidad"], [
        ["Total de requisitos registrados", k["total"]], ["Requisitos aplicables", k["aplicables"]],
        ["Requisitos que CUMPLEN", k["cumple"]], ["Requisitos que CUMPLEN PARCIALMENTE", k["parcial"]],
        ["Requisitos que NO CUMPLEN", k["no_cumple"]], ["Requisitos que NO APLICAN", k["no_aplica"]],
        ["Requisitos PENDIENTES DE EVALUACIÓN", k["pendiente"]], ["Requisitos aplicables evaluados", k["evaluados"]],
    ], [4, 1.2], font=8.5))
    if "pie" in charts:
        B.append(("image", "pie", 12.0, "Figura 1. Distribución de requisitos por estado."))

    sec("Indicadores de cumplimiento")
    B.append(_tbl(["Indicador", "Resultado", "Cálculo"], [
        ["Cumplimiento estricto", fmt_pct(k["pct_cumplimiento"]), "Cumple / aplicables evaluados"],
        ["Cumplimiento parcial", fmt_pct(k["pct_parcial"]), "Parcial / aplicables evaluados"],
        ["Incumplimiento", fmt_pct(k["pct_incumplimiento"]), "No cumple / aplicables evaluados"],
        [f"Avance ponderado (peso parcial = {k['peso_parcial']:.2f})", fmt_pct(k["pct_ponderado"]),
         "(Cumple + peso x Parcial) / aplicables evaluados"],
        ["Avance de la evaluación", fmt_pct(k["pct_avance_evaluacion"]), "Evaluados / aplicables"],
        ["Documentos faltantes", k["docs_faltantes"], "Requisitos con información documentada exigida sin documento"],
        ["Documentos desactualizados (vencidos)", k["docs_desactualizados"], "Próxima revisión anterior a la fecha del informe"],
        ["Documentos vigentes", k["docs_vigentes"], "Vigentes + próximos a vencer"],
        ["Documentos pendientes de aprobación", k["docs_pend_aprobacion"], "Sin fecha de aprobación"],
        ["Brechas abiertas / vencidas", f"{k['brechas_abiertas']} / {k['brechas_vencidas']}", "Plan de acción"],
    ], [2.6, 1.2, 3.0], font=8))
    if "pct" in charts:
        B.append(("image", "pct", 15.5, "Figura 2. Cumplimiento e incumplimiento por capítulo (sobre requisitos evaluados)."))

    sec("Análisis por capítulos y requisitos")
    if stats:
        B.append(_tbl(["Capítulo", "Reg.", "Aplic.", "Cumple", "Parcial", "No cumple", "No aplica", "Pend.", "% Cumpl."],
                      [[s["capitulo"], s["total"], s["aplicables"], s["cumple"], s["parcial"], s["no_cumple"], s["no_aplica"],
                        s["pendiente"], fmt_pct(s["pct_cumplimiento"])] for s in stats],
                      [3.0, 0.6, 0.6, 0.7, 0.7, 0.8, 0.8, 0.6, 0.9], font=7.5))
        if "stacked" in charts:
            B.append(("image", "stacked", 15.5, "Figura 3. Requisitos por capítulo y estado."))
        if "ranking" in charts:
            B.append(("image", "ranking", 14.0, "Figura 4. Ranking de capítulos con mayores deficiencias."))
        for s in stats:
            defic = [r for r in ev_rows if r["capitulo"] == s["capitulo"] and status_of(r) in (C.PARCIAL, C.NO_CUMPLE)]
            B.append(("h2", s["capitulo"]))
            if not defic:
                B.append(("p", "No se registran requisitos con cumplimiento parcial ni incumplimiento en este capítulo."
                          if s["evaluados"] else "No hay requisitos evaluados en este capítulo."))
            else:
                B.append(_tbl(["Numeral", "Requisito", "Estado", "Observaciones / brecha"],
                              [[r["numeral"], r["requisito"], status_of(r), _short(r["observaciones"] or r["brecha"], 250)]
                               for r in sorted(defic, key=lambda r: numeral_key(r["numeral"]))],
                              [0.8, 2.6, 1.3, 3.0], status_col=2))
    else:
        B.append(("p", "No hay requisitos evaluables registrados."))

    B.append(("landscape",))
    B.append(("h1", "Matriz completa de cumplimiento documentario"))
    B.append(_tbl(["N.º", "Numeral", "Requisito", "Tipo de información", "Documento existente", "Versión", "Aprobación",
                   "Responsable", "Estado", "Observaciones / brecha"],
                  [[i, r["numeral"], r["requisito"], r["tipo_info"],
                    _short((r["codigo_documental"] + " " if r["codigo_documental"] else "") + r["documento_existente"], 120),
                    r["version_doc"], fmt_date(r["fecha_aprobacion"]), r["responsable"], status_of(r),
                    _short(r["observaciones"] or r["brecha"], 200)]
                   for i, r in enumerate(sorted(rows, key=lambda r: numeral_key(r["numeral"])), start=1)],
                  [0.45, 0.65, 2.3, 1.5, 2.2, 0.8, 0.9, 1.2, 1.3, 2.5], status_col=8, font=6.8))
    B.append(("portrait",))

    sec("Documentos existentes")
    if docs:
        B.append(_tbl(["Código", "Nombre", "Tipo", "Versión", "Aprobación", "Próx. revisión", "Estado de vigencia"],
                      [[d["codigo"], d["nombre"], d["tipo"], d["version"], fmt_date(d["fecha_aprobacion"]),
                        fmt_date(d["fecha_proxima_revision"]), d["estado_vigencia"]] for d in docs],
                      [0.9, 2.5, 1.1, 0.6, 0.9, 0.9, 1.3], status_col=6, color_map=C.VIG_COLOR, font=7.5))
    else:
        B.append(("p", "No hay documentos registrados en el módulo de gestión documentaria."))
    declared = [r for r in ev_rows if r["documento_existente"].strip()]
    if declared:
        B.append(("h2", "Documentos declarados en la matriz de cumplimiento"))
        B.append(_tbl(["Numeral", "Documento existente", "Código", "Versión", "Aprobación", "Ubicación"],
                      [[r["numeral"], r["documento_existente"], r["codigo_documental"], r["version_doc"],
                        fmt_date(r["fecha_aprobacion"]), _short(r["ubicacion"], 80)]
                       for r in sorted(declared, key=lambda r: numeral_key(r["numeral"]))], [0.7, 2.6, 0.9, 0.6, 0.9, 1.6]))

    sec("Documentos faltantes")
    miss = ctx["missing_docs"]
    if miss:
        B.append(("p", "Requisitos aplicables que exigen información documentada obligatoria y para los que no se declaró ni registró un documento:"))
        B.append(_tbl(["Numeral", "Requisito", "Tipo de información", "Documento requerido"],
                      [[r["numeral"], r["requisito"], r["tipo_info"], _short(r["documento_requerido"], 150)] for r in miss],
                      [0.7, 2.5, 1.4, 2.5]))
    else:
        B.append(("p", "No se identificaron documentos faltantes con los datos registrados."))

    sec("Documentos desactualizados")
    problem = [d for d in docs if d["estado_vigencia"] in (C.VIG_VENCIDO, C.VIG_PROXIMO, C.VIG_PEND_APROB)]
    incomplete = [d for d in docs if d["estado_vigencia"] != C.VIG_OBSOLETO and
                  set(d["faltantes"]) & {"versión", "responsable", "fecha de próxima revisión"}]
    if problem:
        B.append(_tbl(["Código", "Nombre", "Versión", "Próx. revisión", "Situación"],
                      [[d["codigo"], d["nombre"], d["version"], fmt_date(d["fecha_proxima_revision"]), d["estado_vigencia"]]
                       for d in problem], [0.9, 2.8, 0.6, 1.0, 1.5], status_col=4, color_map=C.VIG_COLOR))
    else:
        B.append(("p", "No hay documentos vencidos, próximos a vencer ni pendientes de aprobación."))
    if incomplete:
        B.append(("h2", "Documentos con datos incompletos"))
        B.append(_tbl(["Código", "Nombre", "Datos faltantes"],
                      [[d["codigo"], d["nombre"], ", ".join(d["faltantes"])] for d in incomplete], [0.9, 2.8, 3.0]))

    sec("Requisitos que presentan incumplimientos")
    nonc = [r for r in ev_rows if status_of(r) in (C.NO_CUMPLE, C.PARCIAL)]
    if nonc:
        B.append(_tbl(["Numeral", "Requisito", "Estado", "Observaciones", "Brecha identificada"],
                      [[r["numeral"], r["requisito"], status_of(r), _short(r["observaciones"], 200), _short(r["brecha"], 200)]
                       for r in sorted(nonc, key=lambda r: (status_of(r) != C.NO_CUMPLE, numeral_key(r["numeral"])))],
                      [0.7, 2.0, 1.2, 1.8, 1.8], status_col=2))
    else:
        B.append(("p", "No se registraron requisitos con incumplimiento ni cumplimiento parcial."))

    sec("Brechas identificadas")
    if gaps:
        B.append(_tbl(["Código", "Numeral", "Descripción", "Prioridad", "Estado", "Situación"],
                      [[g["codigo"], g["numeral"], _short(g["descripcion"], 250), g["prioridad"], g["estado"],
                        _gap_situation(g, today)] for g in gaps],
                      [0.7, 0.7, 3.2, 0.8, 1.0, 1.0], status_col=5,
                      color_map={"VENCIDA": "#D64545", "En plazo": "#2E9E4F", "Finalizada": "#9AA0A6"}))
    else:
        B.append(("p", "No hay brechas registradas en el plan de acción."))

    sec("Análisis de los resultados", nar["analisis"])

    sec("Plan de acción recomendado")
    open_gaps = sorted([g for g in gaps if gap_is_open(g)], key=lambda g: (not gap_is_overdue(g, today),
                                                                        g["fecha_vencimiento"] or "9999", g["codigo"]))
    if open_gaps:
        B.append(("p", "Acciones abiertas del plan de acción (las vencidas se muestran primero):"))
        B.append(_tbl(["Código", "Numeral", "Acción correctiva", "Responsable", "Vencimiento", "Estado", "Situación"],
                      [[g["codigo"], g["numeral"], _short(g["accion"] or "(sin acción registrada)", 250), g["responsable"],
                        fmt_date(g["fecha_vencimiento"]), g["estado"], _gap_situation(g, today)] for g in open_gaps],
                      [0.7, 0.7, 2.6, 1.1, 0.9, 0.9, 0.9], status_col=6,
                      color_map={"VENCIDA": "#D64545", "En plazo": "#2E9E4F"}))
    gap_nums = {g["numeral"] for g in gaps if g["origen"] == "Matriz"}
    loose = [r for r in nonc if r["numeral"] not in gap_nums and (r["accion_requerida"] or "").strip()]
    if loose:
        B.append(("h2", "Acciones propuestas en la matriz sin brecha asociada"))
        B.append(_tbl(["Numeral", "Requisito", "Acción requerida", "Responsable", "Fecha límite"],
                      [[r["numeral"], r["requisito"], _short(r["accion_requerida"], 250), r["responsable_accion"],
                        fmt_date(r["fecha_limite"])] for r in loose], [0.7, 1.8, 2.8, 1.1, 0.9]))
    if not open_gaps and not loose:
        B.append(("p", "No hay acciones abiertas registradas. " + (
            "Existen incumplimientos sin plan de acción: genere las brechas desde la matriz." if nonc else "")))

    sec("Conclusiones")
    B.append(("bullets", nar["conclusiones"]))
    sec("Recomendaciones")
    B.append(("bullets", nar["recomendaciones"]))

    sec("Anexos y evidencias")
    B.append(("h2", "Anexo A. Matriz de requisitos legales ambientales"))
    if legal:
        B.append(_tbl(["Norma legal", "Código", "Artículo", "Entidad", "Estado", "Vigencia verificada", "Observaciones"],
                      [[l["norma_legal"], l["codigo"], l["articulo"], l["entidad"], l["estado"],
                        "Sí" if l["vigencia_verificada"] else "No", _short(l["observaciones"], 150)] for l in legal],
                      [1.8, 0.8, 0.6, 1.0, 1.2, 0.8, 1.6], status_col=4))
    else:
        B.append(("p", "No se registraron requisitos legales."))
    B.append(("h2", "Anexo B. Evidencias adjuntas"))
    if ctx["attachments"]:
        B.append(_tbl(["Origen", "Archivo", "Tamaño", "Fecha de carga"],
                      [[a["origen"], a["filename"], fmt_size(a["size"]), fmt_date(a["uploaded_at"])] for a in ctx["attachments"]],
                      [2.2, 3.0, 0.8, 1.0]))
    else:
        B.append(("p", "No se adjuntaron archivos de evidencia."))
    B.append(("note", f"Informe generado automáticamente el {ctx['generated_at']} por {C.APP_SHORT} v{C.APP_VERSION} "
                      "a partir de los datos registrados por el evaluador."))
    return B


# ---------------------------------------------------------------------------
# PDF (ReportLab)
# ---------------------------------------------------------------------------
def pdf_text(s) -> str:
    """Texto seguro para fuentes estándar (WinAnsi) y marcado XML de Paragraph."""
    s = str(s if s is not None else "")
    for a, b in (("≥", ">="), ("≤", "<="), ("→", "->"), ("✓", "OK"), ("–", "–")):
        s = s.replace(a, b)
    out = []
    for ch in s:
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append("?" if ch.strip() else " ")
    return escape("".join(out)).replace("\n", "<br/>")


def _styles() -> dict[str, ParagraphStyle]:
    base = dict(fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=colors.HexColor("#1f2937"))
    return {
        "body": ParagraphStyle("body", alignment=TA_JUSTIFY, spaceAfter=6, **base),
        "bullet": ParagraphStyle("bullet", alignment=TA_JUSTIFY, leftIndent=14, bulletIndent=2, spaceAfter=4, **base),
        "note": ParagraphStyle("note", fontName="Helvetica-Oblique", fontSize=8, leading=11, textColor=colors.HexColor("#6b7280"),
                               spaceBefore=10),
        "H1": ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=GREEN_DARK, spaceBefore=14,
                             spaceAfter=8, keepWithNext=1),
        "H2": ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=BLUE_DARK, spaceBefore=10,
                             spaceAfter=5, keepWithNext=1),
        "caption": ParagraphStyle("caption", fontName="Helvetica-Oblique", fontSize=8, leading=10, alignment=TA_CENTER,
                                  textColor=colors.HexColor("#6b7280"), spaceAfter=10),
        "cover_title": ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=colors.white),
        "cover_sub": ParagraphStyle("cs", fontName="Helvetica", fontSize=12, leading=16, textColor=colors.white),
        "cover_org": ParagraphStyle("co", fontName="Helvetica-Bold", fontSize=18, leading=23, textColor=GREEN_DARK),
        "cover_meta": ParagraphStyle("cm", fontName="Helvetica", fontSize=10.5, leading=16, textColor=colors.HexColor("#374151")),
        "toc": ParagraphStyle("toc", fontName="Helvetica", fontSize=10, leading=17, leftIndent=8),
        "toc_title": ParagraphStyle("tt", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=GREEN_DARK, spaceAfter=10),
    }


def _make_canvas(meta: dict):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages: list[dict] = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            w, h = self._pagesize
            page = self._pageNumber
            self.saveState()
            if page == 1:
                self.setFillColor(GREEN_DARK)
                self.rect(0, 0, w, 1.2 * cm, stroke=0, fill=1)
                self.setFillColor(colors.white)
                self.setFont("Helvetica", 8)
                self.drawString(2 * cm, 0.45 * cm, pdf_text_plain(meta["footer_left"]))
            else:
                self.setStrokeColor(GREEN)
                self.setLineWidth(1)
                self.line(2 * cm, h - 1.7 * cm, w - 2 * cm, h - 1.7 * cm)
                self.setFont("Helvetica-Bold", 8)
                self.setFillColor(GREEN_DARK)
                self.drawString(2 * cm, h - 1.4 * cm, pdf_text_plain(C.APP_SHORT))
                self.setFont("Helvetica", 8)
                self.setFillColor(colors.HexColor("#4b5563"))
                self.drawRightString(w - 2 * cm, h - 1.4 * cm, pdf_text_plain(f"{meta['norma']} | {meta['org']}"))
                self.setStrokeColor(colors.HexColor("#d1d5db"))
                self.line(2 * cm, 1.5 * cm, w - 2 * cm, 1.5 * cm)
                self.drawString(2 * cm, 1.0 * cm, pdf_text_plain(meta["footer_left"]))
                self.drawRightString(w - 2 * cm, 1.0 * cm, f"Página {page} de {total}")
            self.restoreState()
    return NumberedCanvas


def pdf_text_plain(s: str, n: int = 90) -> str:
    out = "".join(ch if _cp1252(ch) else "?" for ch in str(s))
    return out if len(out) <= n else out[: n - 1] + "…"


def _cp1252(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


class _ReportDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name == "H1":
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))


def _pdf_table(spec: dict, avail: float, S: dict) -> Table:
    font = spec["font"]
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=font, leading=font + 2.4, alignment=TA_LEFT)
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    label = ParagraphStyle("label", parent=cell, fontName="Helvetica-Bold", textColor=GREEN_DARK)
    weights = spec["widths"]
    widths = [avail * w / sum(weights) for w in weights]
    data, style = [], [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9ced6")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    start = 0
    if spec["headers"] is not None:
        data.append([Paragraph(pdf_text(h), head) for h in spec["headers"]])
        style += [("BACKGROUND", (0, 0), (-1, 0), GREEN_DARK)]
        start = 1
    for i, row in enumerate(spec["rows"], start=start):
        if spec["headers"] is not None and i % 2 == 0:  # cebra; las celdas de estado la sobrescriben después
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f8fa")))
        cells = []
        for j, val in enumerate(row):
            txt = str(val)
            if spec["headers"] is None and j == 0:
                cells.append(Paragraph(pdf_text(txt), label))
                style.append(("BACKGROUND", (0, i), (0, i), GREEN_LIGHT))
            elif spec["status_col"] == j and txt in spec["color_map"]:
                bg = colors.HexColor(spec["color_map"][txt])
                dark = txt in (C.PARCIAL, C.VIG_PROXIMO)
                st_ = ParagraphStyle("st", parent=cell, fontName="Helvetica-Bold", alignment=TA_CENTER,
                                     textColor=colors.HexColor("#3D3100") if dark else colors.white)
                cells.append(Paragraph(pdf_text(txt), st_))
                style.append(("BACKGROUND", (j, i), (j, i), bg))
            else:
                cells.append(Paragraph(pdf_text(txt), cell))
        data.append(cells)
    t = Table(data, colWidths=widths, repeatRows=1 if spec["headers"] is not None else 0)
    t.setStyle(TableStyle(style))
    return t


def build_pdf(ctx: dict, blocks: list[tuple] | None = None, charts: dict | None = None) -> bytes:
    charts = make_charts(ctx) if charts is None else charts
    blocks = build_blocks(ctx, charts) if blocks is None else blocks
    ev = ctx["evaluation"]
    S = _styles()
    meta = {"norma": ev["norma"], "org": _v(ev["razon_social"], "—"),
            "footer_left": f"Informe de cumplimiento documentario ISO 14001 – {_v(ev['razon_social'], '—')}"}
    buf = io.BytesIO()
    pw, ph = A4
    lw, lh = landscape(A4)
    margin = 2 * cm
    doc = _ReportDoc(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=2.3 * cm, bottomMargin=2.0 * cm,
                     title=f"Informe de cumplimiento documentario – {ev['norma']}", author=_v(ev["evaluador"], C.APP_SHORT),
                     subject=meta["org"])
    f_p = Frame(margin, 2.0 * cm, pw - 2 * margin, ph - 4.3 * cm, id="fp", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    f_l = Frame(margin, 2.0 * cm, lw - 2 * margin, lh - 4.3 * cm, id="fl", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="portrait", frames=[f_p], pagesize=A4),
                          PageTemplate(id="landscape", frames=[f_l], pagesize=landscape(A4))])
    avail_p, avail_l = pw - 2 * margin, lw - 2 * margin
    avail = avail_p

    story: list = []
    # --- Portada ---
    band = Table([[Paragraph("INFORME DE CUMPLIMIENTO DOCUMENTARIO", S["cover_title"])],
                  [Paragraph(f"Sistema de Gestión Ambiental · {pdf_text(ev['norma'])}", S["cover_sub"])]],
                 colWidths=[avail_p])
    band.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREEN_DARK), ("LEFTPADDING", (0, 0), (-1, -1), 18),
                              ("TOPPADDING", (0, 0), (0, 0), 28), ("BOTTOMPADDING", (0, -1), (0, -1), 24)]))
    story += [Spacer(1, 2.5 * cm), band, Spacer(1, 1.6 * cm),
              Paragraph(pdf_text(_v(ev["razon_social"], "Organización sin nombre")), S["cover_org"]), Spacer(1, 0.4 * cm)]
    meta_lines = [f"<b>RUC:</b> {pdf_text(_v(ev['ruc']))}", f"<b>Evaluación:</b> {pdf_text(ev['nombre'])}",
                  f"<b>Evaluador / auditor:</b> {pdf_text(_v(ev['evaluador']))}",
                  f"<b>Fecha de evaluación:</b> {fmt_date(ev['fecha_evaluacion']) or NO_REG}",
                  f"<b>Periodo evaluado:</b> {pdf_text(_period(ev))}", f"<b>Fecha de emisión:</b> {ctx['generated_at']}"]
    story += [Paragraph("<br/>".join(meta_lines), S["cover_meta"]), Spacer(1, 1.2 * cm)]
    if ev["es_demo"]:
        story.append(Paragraph("<b>DATOS DE DEMOSTRACIÓN – INFORMACIÓN FICTICIA</b>", ParagraphStyle(
            "demo", fontName="Helvetica-Bold", fontSize=12, textColor=colors.HexColor("#D64545"))))
    # --- Índice ---
    toc = TableOfContents()
    toc.levelStyles = [S["toc"]]
    story += [NextPageTemplate("portrait"), PageBreak(), Paragraph("Índice", S["toc_title"]), toc, PageBreak()]

    n_h1 = 0
    for blk in blocks:
        kind = blk[0]
        if kind == "h1":
            n_h1 += 1
            story.append(Paragraph(f"{n_h1}. {pdf_text(blk[1])}", S["H1"]))
        elif kind == "h2":
            story.append(Paragraph(pdf_text(blk[1]), S["H2"]))
        elif kind == "p":
            story.append(Paragraph(pdf_text(blk[1]), S["body"]))
        elif kind == "note":
            story.append(Paragraph(pdf_text(blk[1]), S["note"]))
        elif kind == "bullets":
            story += [Paragraph(pdf_text(t), S["bullet"], bulletText="•") for t in blk[1]]
        elif kind == "table":
            story += [_pdf_table(blk[1], avail, S), Spacer(1, 8)]
        elif kind == "image":
            data, aspect = charts[blk[1]]
            w = min(blk[2] * cm, avail)
            story += [Image(io.BytesIO(data), width=w, height=w / aspect), Paragraph(pdf_text(blk[3]), S["caption"])]
        elif kind == "landscape":
            story += [NextPageTemplate("landscape"), PageBreak()]
            avail = avail_l
        elif kind == "portrait":
            story += [NextPageTemplate("portrait"), PageBreak()]
            avail = avail_p
    doc.multiBuild(story, canvasmaker=_make_canvas(meta))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Word (python-docx)
# ---------------------------------------------------------------------------
def build_docx(ctx: dict, blocks: list[tuple] | None = None, charts: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT, WD_SECTION
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    charts = make_charts(ctx) if charts is None else charts
    blocks = build_blocks(ctx, charts) if blocks is None else blocks
    ev = ctx["evaluation"]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Cm(2.0))
    sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2.0)

    def rgb(hexcolor: str) -> RGBColor:
        return RGBColor.from_string(hexcolor.lstrip("#").upper())

    st_ = doc.styles["Normal"]
    st_.font.name, st_.font.size = "Calibri", Pt(10.5)
    for name, size, col in (("Heading 1", 15, C.COLOR_VERDE_OSCURO), ("Heading 2", 12, C.COLOR_AZUL_OSCURO)):
        h = doc.styles[name]
        h.font.name, h.font.size, h.font.bold = "Calibri", Pt(size), True
        h.font.color.rgb = rgb(col)

    def shade(cell, hexcolor: str):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor.lstrip("#"))
        tcPr.append(shd)

    def add_field(par, instr: str):
        run = par.add_run()
        for t, txt in (("begin", None), (None, instr), ("end", None)):
            if t:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), t)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = txt
            run._r.append(el)

    def setup_header_footer(section):
        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False
        hp = section.header.paragraphs[0]
        hp.text = f"{C.APP_SHORT}  |  {ev['norma']}  |  {_v(ev['razon_social'], '—')}"
        hp.runs[0].font.size = Pt(8)
        hp.runs[0].font.color.rgb = rgb(C.COLOR_VERDE_OSCURO)
        fp = section.footer.paragraphs[0]
        fp.text = f"Informe de cumplimiento documentario ISO 14001 – {_v(ev['razon_social'], '—')}    Página "
        add_field(fp, "PAGE")
        fp.add_run(" de ")
        add_field(fp, "NUMPAGES")
        for r in fp.runs:
            r.font.size = Pt(8)

    # Portada
    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("INFORME DE CUMPLIMIENTO DOCUMENTARIO")
    r.bold, r.font.size = True, Pt(26)
    r.font.color.rgb = rgb(C.COLOR_VERDE_OSCURO)
    p = doc.add_paragraph()
    r = p.add_run(f"Sistema de Gestión Ambiental · {ev['norma']}")
    r.font.size = Pt(14)
    r.font.color.rgb = rgb(C.COLOR_VERDE)
    doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run(_v(ev["razon_social"], "Organización sin nombre"))
    r.bold, r.font.size = True, Pt(18)
    for label, val in (("RUC", _v(ev["ruc"])), ("Evaluación", ev["nombre"]), ("Evaluador / auditor", _v(ev["evaluador"])),
                       ("Fecha de evaluación", fmt_date(ev["fecha_evaluacion"]) or NO_REG), ("Periodo evaluado", _period(ev)),
                       ("Fecha de emisión", ctx["generated_at"])):
        p = doc.add_paragraph()
        p.add_run(f"{label}: ").bold = True
        p.add_run(str(val))
    if ev["es_demo"]:
        p = doc.add_paragraph()
        r = p.add_run("DATOS DE DEMOSTRACIÓN – INFORMACIÓN FICTICIA")
        r.bold = True
        r.font.color.rgb = rgb("#D64545")
    doc.add_page_break()
    # Índice (estático)
    doc.add_heading("Índice", level=1)
    n = 0
    for blk in blocks:
        if blk[0] == "h1":
            n += 1
            doc.add_paragraph(f"{n}. {blk[1]}")
    doc.add_page_break()
    setup_header_footer(sec)

    def new_section(landscape_mode: bool):
        s = doc.add_section(WD_SECTION.NEW_PAGE)
        s.orientation = WD_ORIENT.LANDSCAPE if landscape_mode else WD_ORIENT.PORTRAIT
        w, h = (Cm(29.7), Cm(21.0)) if landscape_mode else (Cm(21.0), Cm(29.7))
        s.page_width, s.page_height = w, h
        s.left_margin = s.right_margin = Cm(2.0)
        return s

    avail_cm = 17.0
    n_h1 = 0
    for blk in blocks:
        kind = blk[0]
        if kind == "h1":
            n_h1 += 1
            doc.add_heading(f"{n_h1}. {blk[1]}", level=1)
        elif kind == "h2":
            doc.add_heading(blk[1], level=2)
        elif kind == "p":
            doc.add_paragraph(str(blk[1])).alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        elif kind == "note":
            p = doc.add_paragraph()
            r = p.add_run(str(blk[1]))
            r.italic, r.font.size = True, Pt(8)
        elif kind == "bullets":
            for t in blk[1]:
                doc.add_paragraph(str(t), style="List Bullet")
        elif kind == "image":
            data, aspect = charts[blk[1]]
            w_cm = min(blk[2], avail_cm)
            doc.add_picture(io.BytesIO(data), width=Cm(w_cm))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp = doc.add_paragraph(str(blk[3]))
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.runs[0].italic, cp.runs[0].font.size = True, Pt(8)
        elif kind == "landscape":
            new_section(True)
            avail_cm = 25.7
        elif kind == "portrait":
            new_section(False)
            avail_cm = 17.0
        elif kind == "table":
            spec = blk[1]
            ncols = len(spec["rows"][0]) if spec["rows"] else len(spec["headers"] or [])
            has_head = spec["headers"] is not None
            t = doc.add_table(rows=(1 if has_head else 0) + len(spec["rows"]), cols=ncols)
            t.style = "Table Grid"
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            t.autofit = False
            weights = spec["widths"]
            fs = Pt(max(6.5, min(spec["font"], 9)))
            if has_head:
                for j, h in enumerate(spec["headers"]):
                    c = t.rows[0].cells[j]
                    c.text = ""
                    run = c.paragraphs[0].add_run(str(h))
                    run.bold, run.font.size = True, fs
                    run.font.color.rgb = rgb("#FFFFFF")
                    shade(c, C.COLOR_VERDE_OSCURO)
                tr = t.rows[0]._tr
                trPr = tr.get_or_add_trPr()
                hdr = OxmlElement("w:tblHeader")
                hdr.set(qn("w:val"), "true")
                trPr.append(hdr)
            for i, row in enumerate(spec["rows"], start=1 if has_head else 0):
                for j, val in enumerate(row):
                    c = t.rows[i].cells[j]
                    c.text = ""
                    run = c.paragraphs[0].add_run(str(val))
                    run.font.size = fs
                    txt = str(val)
                    if not has_head and j == 0:
                        run.bold = True
                        shade(c, C.COLOR_VERDE_CLARO)
                    elif spec["status_col"] == j and txt in spec["color_map"]:
                        run.bold = True
                        dark = txt in (C.PARCIAL, C.VIG_PROXIMO)
                        run.font.color.rgb = rgb("#3D3100" if dark else "#FFFFFF")
                        shade(c, spec["color_map"][txt])
            for j, col in enumerate(t.columns):
                col.width = Cm(avail_cm * weights[j] / sum(weights))
            for row in t.rows:
                for j, c in enumerate(row.cells):
                    c.width = Cm(avail_cm * weights[j] / sum(weights))
            doc.add_paragraph()
    # encabezado/pie en secciones agregadas
    for s in doc.sections[1:]:
        setup_header_footer(s)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_excel(ctx: dict) -> bytes:
    return excel_io.build_workbook(ctx)


def generate_all(db: Database, eval_id: int) -> dict:
    """Genera PDF, Word y Excel. Un fallo en un formato no impide generar los demás."""
    ctx = build_context(db, eval_id)
    out: dict = {"generated_at": ctx["generated_at"], "errors": {}}
    charts: dict = {}
    try:
        charts = make_charts(ctx)
    except Exception as exc:  # los gráficos no deben impedir el informe
        out["errors"]["gráficos"] = str(exc)
    blocks = build_blocks(ctx, charts)
    for key, fn in (("pdf", lambda: build_pdf(ctx, blocks, charts)), ("docx", lambda: build_docx(ctx, blocks, charts)),
                    ("xlsx", lambda: build_excel(ctx))):
        try:
            out[key] = fn()
        except Exception as exc:
            out[key] = None
            out["errors"][key] = f"{type(exc).__name__}: {exc}"
    return out


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    ui.banner("Informes", "Generación automática del informe técnico de cumplimiento documentario")
    data = load_bundle(db, eval_id)
    k = data["kpis"]
    issues = []
    for field, label in (("razon_social", "razón social"), ("ruc", "RUC"), ("alcance_sga", "alcance del SGA"),
                         ("evaluador", "evaluador")):
        if not str(ev[field]).strip():
            issues.append(f"Falta registrar: {label}.")
    if k["pendiente"]:
        issues.append(f"{k['pendiente']} requisito(s) siguen pendientes de evaluación: el informe será parcial.")
    if k["evaluados"] == 0:
        issues.append("No hay requisitos evaluados: los porcentajes aparecerán como N/D.")
    for i in issues:
        ui.alert("⚠️ " + i, "amber")
    if not issues:
        ui.alert("✅ La evaluación está completa y lista para generar el informe.", "green")
    st.markdown("El informe incluye portada, índice, 21 apartados (datos generales, metodología, resultados, indicadores, "
                "análisis por capítulo, matriz completa, documentos, brechas, plan de acción, conclusiones y recomendaciones) y anexos. "
                "Las conclusiones se redactan únicamente con los resultados registrados.")
    if st.button("GENERAR INFORME DE CUMPLIMIENTO DOCUMENTARIO", type="primary", key="btn_generar_informe"):
        with st.spinner("Generando informe (PDF, Word y Excel)…"):
            st.session_state.setdefault("report_files", {})[eval_id] = generate_all(db, eval_id)
    files = st.session_state.get("report_files", {}).get(eval_id)
    if files:
        st.success(f"Informe generado el {files['generated_at']}.")
        for fmt, err in files["errors"].items():
            st.error(f"No se pudo generar {fmt}: {err}")
        base = f"informe_cumplimiento_ISO14001_{eval_id}"
        c1, c2, c3 = st.columns(3)
        mimes = {"pdf": "application/pdf",
                 "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
        for col, (key, label) in zip((c1, c2, c3), (("pdf", "⬇ Descargar PDF"), ("docx", "⬇ Descargar Word"),
                                                    ("xlsx", "⬇ Descargar Excel"))):
            if files.get(key):
                col.download_button(label, data=files[key], file_name=f"{base}.{key}", mime=mimes[key], key=f"dl_{key}_{eval_id}")
        st.caption("El informe se genera con los datos al momento de presionar el botón. Si modifica la matriz, vuelva a generarlo.")
