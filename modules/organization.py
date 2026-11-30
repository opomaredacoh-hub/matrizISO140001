"""Datos de la organización y administración de evaluaciones (crear, editar, consultar anteriores)."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from . import compliance_matrix as cm
from . import constants as C
from . import ui_common as ui
from .database import Database, DuplicateError
from .metrics import compute_counts, compute_percentages, fmt_date, fmt_pct, parse_date
from .security import validate_ruc

REQUIRED = {"nombre": "Nombre de la evaluación", "razon_social": "Razón social", "ruc": "RUC",
            "alcance_sga": "Alcance del SGA", "evaluador": "Nombre del evaluador o auditor",
            "fecha_evaluacion": "Fecha de evaluación"}


def validate_org(data: dict, allow_demo: bool = False) -> tuple[list[str], list[str]]:
    """Devuelve (errores, advertencias)."""
    errors, warnings = [], []
    for k, label in REQUIRED.items():
        if not str(data.get(k, "")).strip():
            errors.append(f"{label} es obligatorio.")
    if data.get("ruc"):
        ok, warn = validate_ruc(data["ruc"], allow_demo)
        if not ok:
            errors.append(warn or "RUC no válido.")
        elif warn:
            warnings.append(warn)
    try:
        if int(data.get("num_trabajadores", 0)) < 0:
            errors.append("El número de trabajadores no puede ser negativo.")
    except (TypeError, ValueError):
        errors.append("El número de trabajadores debe ser un entero.")
    ini, fin = parse_date(data.get("periodo_inicio")), parse_date(data.get("periodo_fin"))
    if ini and fin and fin < ini:
        errors.append("El fin del periodo de evaluación no puede ser anterior a su inicio.")
    if data.get("norma") not in C.NORMAS:
        errors.append("Seleccione una versión de la norma válida.")
    return errors, warnings


def create_evaluation(db: Database, data: dict) -> int:
    eval_id = db.create_evaluation(data)
    cm.seed_matrix(db, eval_id, data["norma"])
    return eval_id


def evaluation_summary(db: Database, eval_id: int) -> dict:
    ev = db.get_evaluation(eval_id)
    counts = compute_counts(cm.list_matrix(db, eval_id))
    return {**counts, **compute_percentages(counts, ev["peso_parcial"])}


def _form_fields(prefix: str, ev: dict | None, norma_locked: bool) -> dict:
    ev = ev or {}
    today = date.today().isoformat()
    data: dict = {}
    c1, c2 = st.columns(2)
    data["nombre"] = c1.text_input("Nombre de la evaluación *", ev.get("nombre", ""), key=f"{prefix}_nombre",
                                   placeholder="Ej.: Evaluación documentaria 2026-I")
    if norma_locked:
        c2.text_input("Versión de la norma", ev.get("norma", ""), disabled=True, key=f"{prefix}_norma_ro",
                      help="La versión se fija al crear la evaluación. Para evaluar otra edición cree una evaluación nueva.")
        data["norma"] = ev.get("norma", C.DEFAULT_NORMA)
    else:
        data["norma"] = c2.selectbox("Versión de la norma *", C.NORMAS, key=f"{prefix}_norma",
                                     help="ISO 14001:2026 es la edición vigente; 2015 se ofrece para evaluaciones de transición.")
    c1, c2, c3 = st.columns(3)
    data["razon_social"] = c1.text_input("Razón social *", ev.get("razon_social", ""), key=f"{prefix}_rs")
    data["ruc"] = c2.text_input("RUC *", ev.get("ruc", ""), max_chars=11, key=f"{prefix}_ruc")
    data["nombre_comercial"] = c3.text_input("Nombre comercial", ev.get("nombre_comercial", ""), key=f"{prefix}_nc")
    c1, c2 = st.columns(2)
    data["sector"] = c1.text_input("Sector económico", ev.get("sector", ""), key=f"{prefix}_sector")
    data["actividad"] = c2.text_input("Actividad económica", ev.get("actividad", ""), key=f"{prefix}_act")
    c1, c2, c3 = st.columns([2, 3, 1])
    data["ubicacion"] = c1.text_input("Ubicación (departamento / provincia / distrito)", ev.get("ubicacion", ""), key=f"{prefix}_ubi")
    data["direccion"] = c2.text_input("Dirección", ev.get("direccion", ""), key=f"{prefix}_dir")
    data["num_trabajadores"] = int(c3.number_input("N.º de trabajadores", min_value=0, step=1,
                                                   value=int(ev.get("num_trabajadores", 0) or 0), key=f"{prefix}_nt"))
    data["procesos_principales"] = st.text_area("Procesos principales", ev.get("procesos_principales", ""), height=80,
                                                key=f"{prefix}_proc")
    data["alcance_sga"] = st.text_area("Alcance del Sistema de Gestión Ambiental *", ev.get("alcance_sga", ""), height=90,
                                       key=f"{prefix}_alc")
    c1, c2 = st.columns(2)
    data["responsable_sga"] = c1.text_input("Responsable del SGA", ev.get("responsable_sga", ""), key=f"{prefix}_rsga")
    data["evaluador"] = c2.text_input("Nombre del evaluador o auditor *", ev.get("evaluador", ""), key=f"{prefix}_evalr")
    c1, c2, c3 = st.columns(3)
    with c1:
        data["fecha_evaluacion"] = ui.date_input_opt("Fecha de evaluación *", ev.get("fecha_evaluacion") or today, f"{prefix}_fe")
    with c2:
        data["periodo_inicio"] = ui.date_input_opt("Periodo de evaluación – desde", ev.get("periodo_inicio"), f"{prefix}_pi")
    with c3:
        data["periodo_fin"] = ui.date_input_opt("Periodo de evaluación – hasta", ev.get("periodo_fin"), f"{prefix}_pf")
    for k in data:
        if isinstance(data[k], str):
            data[k] = data[k].strip()
    return data


def render(db: Database, eval_id: int | None) -> None:
    ui.banner("Datos de la organización", "Registro y edición de los datos de la evaluación")
    tabs = ["🆕 Nueva evaluación", "📚 Evaluaciones registradas"]
    if eval_id:
        tabs.insert(0, "✏️ Editar evaluación activa")
    t = st.tabs(tabs)
    i = 0
    if eval_id:
        with t[0]:
            _edit_active(db, eval_id)
        i = 1
    with t[i]:
        _new_evaluation(db)
    with t[i + 1]:
        _list_evaluations(db, eval_id)


def _edit_active(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    with st.form(f"org_edit_{eval_id}"):
        data = _form_fields(ui.vkey(f"oe{eval_id}", ev), ev, norma_locked=True)
        sent = st.form_submit_button("💾 Guardar cambios")
    if sent:
        errors, warns = validate_org(data, allow_demo=bool(ev["es_demo"]))
        if errors:
            for e in errors:
                st.error(e)
            return
        data.pop("norma", None)
        db.update_evaluation(eval_id, data)
        ui.flash("Datos de la organización actualizados." + (" " + " ".join(warns) if warns else ""),
                 "warning" if warns else "success")
        ui.rerun()


def _new_evaluation(db: Database) -> None:
    st.caption("Complete los datos de la organización. Se creará una nueva evaluación con la matriz cargada desde el catálogo.")
    with st.form("org_new"):
        data = _form_fields("onew", None, norma_locked=False)
        sent = st.form_submit_button("➕ Crear evaluación")
    if sent:
        errors, warns = validate_org(data)
        if errors:
            for e in errors:
                st.error(e)
            return
        data["peso_parcial"] = 0.5
        new_id = create_evaluation(db, data)
        ui.select_evaluation(new_id)
        ui.flash(f"Evaluación creada (n.º {new_id}) y matriz cargada." + (" " + " ".join(warns) if warns else ""))
        ui.rerun()


def _list_evaluations(db: Database, current: int | None) -> None:
    evs = db.list_evaluations()
    if not evs:
        st.info("Todavía no hay evaluaciones registradas.")
        return
    recs = []
    for e in evs:
        s = evaluation_summary(db, e["id"])
        recs.append({"ID": e["id"], "Evaluación": e["nombre"] + (" [DEMO]" if e["es_demo"] else ""),
                     "Organización": e["razon_social"], "Norma": e["norma"],
                     "Fecha": fmt_date(e["fecha_evaluacion"]), "Evaluados": s["evaluados"], "Pendientes": s["pendiente"],
                     "% cumplimiento": fmt_pct(s["pct_cumplimiento"]), "Actualizada": fmt_date(e["updated_at"])})
    ui.wide_dataframe(pd.DataFrame(recs))
    ids = [e["id"] for e in evs]
    sel = st.selectbox("Abrir evaluación", ids, index=ids.index(current) if current in ids else 0,
                       format_func=lambda i: next(f"{e['id']} – {e['nombre']}" for e in evs if e["id"] == i), key="org_open")
    if st.button("Abrir evaluación seleccionada", key="org_open_btn"):
        ui.select_evaluation(sel)
        ui.rerun()
