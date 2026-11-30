"""Matriz de requisitos legales ambientales.

El sistema NO incluye normas precargadas ni declara su vigencia: el usuario registra sus propias obligaciones
con su fuente de referencia y marca si verificó la vigencia en una fuente oficial.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import constants as C
from . import excel_io
from . import ui_common as ui
from .database import Database, DuplicateError, now_iso
from .metrics import fmt_date, legal_kpis, parse_date

FIELDS = ["norma_legal", "codigo", "articulo", "entidad", "descripcion", "actividad", "evidencia", "responsable",
          "fecha_evaluacion", "estado", "observaciones", "acciones_pendientes", "fuente"]


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def list_legal(db: Database, eval_id: int) -> list[dict]:
    return db.select("legal", {"evaluation_id": eval_id}, order_by="norma_legal, codigo, articulo")


def validate_legal(data: dict, existing: list[dict], legal_id: int | None = None,
                   n_attachments: int = 0) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    if not str(data.get("norma_legal", "")).strip():
        errors.append("La norma legal es obligatoria.")
    if data.get("estado") not in C.ESTADOS:
        errors.append("Estado de cumplimiento no válido.")
    if data.get("fecha_evaluacion") and parse_date(data["fecha_evaluacion"]) is None:
        errors.append("La fecha de evaluación no es válida.")
    key = (str(data.get("norma_legal", "")).strip().casefold(), str(data.get("codigo", "")).strip().casefold(),
           str(data.get("articulo", "")).strip().casefold())
    if any((d["norma_legal"].strip().casefold(), d["codigo"].strip().casefold(), d["articulo"].strip().casefold()) == key
           and d["id"] != legal_id for d in existing):
        errors.append("Ya existe una obligación con la misma norma, código y artículo.")
    if data.get("estado") == C.NO_APLICA and not str(data.get("observaciones", "")).strip():
        errors.append("NO APLICA exige una justificación en «Observaciones».")
    if data.get("estado") == C.CUMPLE:
        if not (str(data.get("evidencia", "")).strip() or n_attachments > 0):
            errors.append("CUMPLE exige describir la evidencia de cumplimiento o adjuntar un archivo.")
        if not data.get("vigencia_verificada"):
            warnings.append("Se recomienda verificar la vigencia de la norma en una fuente oficial antes de evaluar el cumplimiento.")
    return errors, warnings


def save_legal(db: Database, eval_id: int, data: dict, legal_id: int | None = None) -> int:
    payload = {f: str(data.get(f, "") or "").strip() for f in FIELDS}
    payload["vigencia_verificada"] = int(bool(data.get("vigencia_verificada")))
    payload["updated_at"] = now_iso()
    if legal_id:
        db.update("legal", legal_id, payload)
        return legal_id
    payload["evaluation_id"] = eval_id
    return db.insert("legal", payload)


def canon_estado(value: str) -> str | None:
    key = excel_io.normalize_header(value)
    return next((e for e in C.ESTADOS if excel_io.normalize_header(e) == key), None)


def apply_legal_import(db: Database, eval_id: int, imported: list[dict]) -> dict:
    report = {"agregados": 0, "actualizados": 0, "rechazados": []}
    for rec in imported:
        label = f"Fila {rec.get('_row')} ({rec.get('norma_legal', '')})"
        estado = canon_estado(rec.get("estado", "")) if rec.get("estado") else C.PENDIENTE
        if estado is None:
            report["rechazados"].append(f"{label}: estado no válido «{rec.get('estado')}».")
            continue
        data = {**rec, "estado": estado}
        existing = list_legal(db, eval_id)
        key = (data.get("norma_legal", "").casefold(), data.get("codigo", "").casefold(), data.get("articulo", "").casefold())
        match = next((d for d in existing if (d["norma_legal"].casefold(), d["codigo"].casefold(),
                                              d["articulo"].casefold()) == key), None)
        n_att = db.count("attachments", {"owner_type": "legal", "owner_id": match["id"]}) if match else 0
        errors, _ = validate_legal(data, existing, match["id"] if match else None, n_att)
        if errors:
            report["rechazados"].append(f"{label}: " + " ".join(errors))
            continue
        save_legal(db, eval_id, data, match["id"] if match else None)
        report["actualizados" if match else "agregados"] += 1
    return report


def legal_to_workbook(rows: list[dict]) -> bytes:
    recs = [[r["norma_legal"], r["codigo"], r["articulo"], r["entidad"], r["descripcion"], r["actividad"], r["evidencia"],
             r["responsable"], r["fecha_evaluacion"], r["estado"], r["observaciones"], r["acciones_pendientes"],
             r["fuente"], "Sí" if r["vigencia_verificada"] else "No"] for r in rows]
    return excel_io.build_simple_table("Requisitos legales", [h for _, h in excel_io.LEGAL_COLUMNS], recs,
                                       [28, 16, 12, 20, 40, 24, 30, 18, 14, 22, 30, 30, 28, 12])


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    ui.banner("Matriz de requisitos legales ambientales", f"Obligaciones de cumplimiento · {ev['razon_social'] or ev['nombre']}")
    st.info("Registre sus propias obligaciones legales con su fuente de referencia (p. ej. el texto oficial en el diario "
            "oficial o en el portal de la entidad emisora). El sistema **no declara vigencia**: marque «Vigencia verificada» "
            "solo después de comprobarla en una fuente oficial.")
    rows = list_legal(db, eval_id)
    k = legal_kpis(rows)
    cols = st.columns(5)
    for col, (label, key, color) in zip(cols, [
            ("Obligaciones", "legal_total", None), ("Cumple", "legal_cumple", C.ESTADO_COLOR[C.CUMPLE]),
            ("Parcial", "legal_parcial", C.ESTADO_COLOR[C.PARCIAL]), ("No cumple", "legal_no_cumple", C.ESTADO_COLOR[C.NO_CUMPLE]),
            ("Pendientes", "legal_pendiente", C.ESTADO_COLOR[C.PENDIENTE])]):
        with col:
            ui.kpi_card(label, k[key], color)
    st.caption(f"Cumplimiento legal (cumple / evaluadas, sin «No aplica» ni pendientes): "
               f"{'N/D' if k['legal_pct_cumplimiento'] is None else str(k['legal_pct_cumplimiento']) + ' %'}")

    t1, t2, t3 = st.tabs(["⚖️ Registro", "✏️ Agregar / editar obligación", "📥 Importar / exportar"])
    with t1:
        f1, f2 = st.columns(2)
        est = f1.multiselect("Estado", C.ESTADOS, key="lg_f_est")
        txt = f2.text_input("Buscar", key="lg_f_txt").strip().casefold()
        view = [r for r in rows if (not est or r["estado"] in est) and (
            not txt or txt in r["norma_legal"].casefold() or txt in r["descripcion"].casefold() or txt in r["codigo"].casefold())]
        if not view:
            st.info("No hay obligaciones legales registradas con esos criterios.")
        else:
            df = pd.DataFrame([{"Norma legal": r["norma_legal"], "Código": r["codigo"], "Artículo": r["articulo"],
                                "Entidad": r["entidad"], "Obligación": r["descripcion"], "Actividad": r["actividad"],
                                "Responsable": r["responsable"], "Evaluación": fmt_date(r["fecha_evaluacion"]),
                                "Estado": r["estado"], "Vigencia verificada": "Sí" if r["vigencia_verificada"] else "No",
                                "Acciones pendientes": r["acciones_pendientes"]} for r in view])
            ui.wide_dataframe(ui.style_estado(df))
    with t2:
        _tab_edit(db, ev, rows)
    with t3:
        st.download_button("⬇ Exportar matriz legal (Excel)", data=legal_to_workbook(rows),
                           file_name=f"matriz_legal_{eval_id}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="lg_dl")
        st.markdown("**Importar obligaciones desde Excel** (hoja «Requisitos legales»; use el archivo exportado como plantilla).")
        up = st.file_uploader("Archivo Excel (.xlsx)", type=["xlsx"], key="lg_up")
        if up is not None:
            try:
                imported, errs = excel_io.parse_legal_workbook(up.getvalue())
            except ValueError as exc:
                st.error(str(exc))
                return
            st.info(f"{len(imported)} fila(s) leída(s).")
            for e in errs[:20]:
                st.warning(e)
            if imported and st.button("Aplicar importación", key="lg_apply"):
                rep = apply_legal_import(db, eval_id, imported)
                ui.flash(f"Importación: {rep['agregados']} agregada(s), {rep['actualizados']} actualizada(s), "
                         f"{len(rep['rechazados'])} rechazada(s).")
                st.session_state["lg_import_report"] = rep
                ui.rerun()
        rep = st.session_state.get("lg_import_report")
        if rep and rep["rechazados"]:
            with st.expander("Filas rechazadas", expanded=True):
                for m in rep["rechazados"]:
                    st.write("• " + m)


def _tab_edit(db: Database, ev: dict, rows: list[dict]) -> None:
    options = [0] + [r["id"] for r in rows]
    if "_pending_lg_sel" in st.session_state:
        st.session_state["lg_sel"] = st.session_state.pop("_pending_lg_sel")
    if st.session_state.get("lg_sel") not in options:
        st.session_state["lg_sel"] = 0
    labels = {0: "➕ Nueva obligación"} | {r["id"]: f"{r['norma_legal']} {r['codigo']} {r['articulo']}".strip() for r in rows}
    lid = st.selectbox("Obligación", options, format_func=lambda i: labels[i], key="lg_sel")
    cur = next((r for r in rows if r["id"] == lid), {})
    k = ui.vkey(f"lg_{lid}", cur)
    with st.form(f"form_{k}"):
        c1, c2, c3 = st.columns([3, 1, 1])
        norma = c1.text_input("Norma legal *", cur.get("norma_legal", ""), key=f"{k}_n", placeholder="Nombre de la norma legal")
        codigo = c2.text_input("Código o número", cur.get("codigo", ""), key=f"{k}_c")
        art = c3.text_input("Artículo aplicable", cur.get("articulo", ""), key=f"{k}_a")
        c1, c2 = st.columns(2)
        entidad = c1.text_input("Entidad emisora", cur.get("entidad", ""), key=f"{k}_e")
        actividad = c2.text_input("Actividad relacionada", cur.get("actividad", ""), key=f"{k}_act")
        desc = st.text_area("Descripción de la obligación", cur.get("descripcion", ""), height=80, key=f"{k}_d")
        evid = st.text_area("Evidencia de cumplimiento", cur.get("evidencia", ""), height=70, key=f"{k}_ev")
        c1, c2, c3 = st.columns(3)
        resp = c1.text_input("Responsable", cur.get("responsable", ""), key=f"{k}_r")
        with c2:
            fecha = ui.date_input_opt("Fecha de evaluación", cur.get("fecha_evaluacion"), f"{k}_f")
        estado = c3.selectbox("Estado de cumplimiento", C.ESTADOS,
                              index=C.ESTADOS.index(cur["estado"]) if cur.get("estado") in C.ESTADOS else 4, key=f"{k}_s")
        obs = st.text_area("Observaciones (justificación si NO APLICA)", cur.get("observaciones", ""), height=70, key=f"{k}_o")
        acc = st.text_area("Acciones pendientes", cur.get("acciones_pendientes", ""), height=60, key=f"{k}_ap")
        fuente = st.text_input("Fuente de referencia (enlace o cita oficial)", cur.get("fuente", ""), key=f"{k}_fu")
        vv = st.checkbox("Vigencia verificada en una fuente oficial", bool(cur.get("vigencia_verificada")), key=f"{k}_vv")
        sent = st.form_submit_button("💾 Guardar obligación")
    if sent:
        data = {"norma_legal": norma, "codigo": codigo, "articulo": art, "entidad": entidad, "descripcion": desc,
                "actividad": actividad, "evidencia": evid, "responsable": resp, "fecha_evaluacion": fecha,
                "estado": estado, "observaciones": obs, "acciones_pendientes": acc, "fuente": fuente,
                "vigencia_verificada": vv}
        n_att = db.count("attachments", {"owner_type": "legal", "owner_id": lid}) if lid else 0
        errors, warns = validate_legal(data, rows, lid or None, n_att)
        if errors:
            for e in errors:
                st.error(e)
        else:
            try:
                new_id = save_legal(db, ev["id"], data, lid or None)
            except DuplicateError:
                st.error("Ya existe una obligación con la misma norma, código y artículo.")
            else:
                st.session_state["_pending_lg_sel"] = new_id
                ui.flash("Obligación guardada." + (" " + " ".join(warns) if warns else ""), "warning" if warns else "success")
                ui.rerun()
    if lid:
        st.markdown("---")
        ui.attachments_widget(db, ev["id"], "legal", lid, f"att_lg_{lid}")
        with st.expander("🗑 Eliminar esta obligación"):
            ok = st.checkbox("Confirmo que deseo eliminar la obligación y sus adjuntos", key=f"{k}_delok")
            if st.button("Eliminar obligación", key=f"{k}_del", disabled=not ok):
                db.delete_with_attachments("legal", lid, "legal")
                st.session_state["_pending_lg_sel"] = 0
                ui.flash("Obligación eliminada.")
                ui.rerun()
