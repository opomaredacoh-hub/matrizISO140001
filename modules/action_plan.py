"""Brechas y plan de acción: generación desde la matriz, seguimiento y listado de acciones pendientes y vencidas."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from . import compliance_matrix as cm
from . import constants as C
from . import ui_common as ui
from .database import Database, DuplicateError, now_iso
from .metrics import (fmt_date, gap_is_open, gap_is_overdue, gaps_summary, next_gap_code, numeral_key, parse_date,
                      status_of)

PRIORIDAD_POR_ESTADO = {C.NO_CUMPLE: "Alta", C.PARCIAL: "Media"}
FIELDS = ["codigo", "numeral", "origen", "descripcion", "causa", "consecuencia", "prioridad", "accion", "responsable",
          "fecha_inicio", "fecha_vencimiento", "estado", "evidencia_cierre", "verificacion_eficacia"]


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def list_gaps(db: Database, eval_id: int) -> list[dict]:
    return sorted(db.select("gaps", {"evaluation_id": eval_id}, order_by="codigo"), key=lambda g: g["codigo"])


def situation(gap: dict, today: date | None = None) -> str:
    if not gap_is_open(gap):
        return "Finalizada"
    return "VENCIDA" if gap_is_overdue(gap, today) else "En plazo"


def validate_gap(data: dict, existing: list[dict], gap_id: int | None = None) -> list[str]:
    errors = []
    if not str(data.get("codigo", "")).strip():
        errors.append("El código de la brecha es obligatorio.")
    elif any(g["codigo"].casefold() == data["codigo"].strip().casefold() and g["id"] != gap_id for g in existing):
        errors.append(f"Ya existe una brecha con el código «{data['codigo']}».")
    if not str(data.get("descripcion", "")).strip():
        errors.append("La descripción del incumplimiento es obligatoria.")
    if data.get("prioridad") not in C.PRIORIDADES:
        errors.append("Prioridad no válida.")
    if data.get("estado") not in C.ESTADOS_BRECHA:
        errors.append("Estado de implementación no válido.")
    ini, fin = parse_date(data.get("fecha_inicio")), parse_date(data.get("fecha_vencimiento"))
    if ini and fin and fin < ini:
        errors.append("La fecha de vencimiento no puede ser anterior a la de inicio.")
    if data.get("estado") in (C.G_VERIFICADA, C.G_CERRADA):
        if not str(data.get("evidencia_cierre", "")).strip():
            errors.append("Una brecha Verificada o Cerrada exige registrar la evidencia de cierre.")
    if data.get("estado") == C.G_CERRADA and not str(data.get("verificacion_eficacia", "")).strip():
        errors.append("Una brecha Cerrada exige registrar la verificación de eficacia.")
    return errors


def save_gap(db: Database, eval_id: int, data: dict, gap_id: int | None = None) -> int:
    payload = {f: str(data.get(f, "") or "").strip() for f in FIELDS}
    payload["updated_at"] = now_iso()
    if gap_id:
        db.update("gaps", gap_id, payload)
        return gap_id
    payload["evaluation_id"] = eval_id
    return db.insert("gaps", payload)


def generate_from_matrix(db: Database, eval_id: int) -> dict:
    """Crea una brecha por cada requisito NO CUMPLE / CUMPLE PARCIALMENTE que aún no tenga brecha de origen 'Matriz'.

    Los textos provienen de lo que el evaluador registró en la matriz; si no registró nada, se deja una
    descripción neutra para que la complete (no se inventa causa ni consecuencia).
    """
    gaps = list_gaps(db, eval_id)
    covered = {g["numeral"] for g in gaps if g["origen"] == "Matriz"}
    created, skipped = 0, 0
    codes = [g["codigo"] for g in gaps]
    new_rows = []
    for r in sorted(cm.list_matrix(db, eval_id), key=lambda r: numeral_key(r["numeral"])):
        st_ = status_of(r)
        if r.get("informativo") or st_ not in PRIORIDAD_POR_ESTADO:
            continue
        if r["numeral"] in covered:
            skipped += 1
            continue
        code = next_gap_code(codes)
        codes.append(code)
        desc = r["brecha"] or (f"Requisito {r['numeral']} ({r['requisito']}) evaluado como {st_}. "
                               "Completar la descripción del incumplimiento.")
        new_rows.append({
            "evaluation_id": eval_id, "codigo": code, "numeral": r["numeral"], "origen": "Matriz",
            "descripcion": desc, "causa": "", "consecuencia": "", "prioridad": PRIORIDAD_POR_ESTADO[st_],
            "accion": r["accion_requerida"], "responsable": r["responsable_accion"], "fecha_inicio": "",
            "fecha_vencimiento": r["fecha_limite"], "estado": C.G_PENDIENTE, "evidencia_cierre": "",
            "verificacion_eficacia": "", "updated_at": now_iso()})
        created += 1
    db.insert_many("gaps", new_rows)
    return {"creadas": created, "ya_existian": skipped}


def pending_and_overdue(gaps: list[dict], today: date | None = None) -> list[dict]:
    """Acciones abiertas, las vencidas primero y luego por fecha de vencimiento."""
    open_ = [g for g in gaps if gap_is_open(g)]
    return sorted(open_, key=lambda g: (not gap_is_overdue(g, today), g["fecha_vencimiento"] or "9999-12-31", g["codigo"]))


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    ui.banner("Brechas y plan de acción", f"Seguimiento de acciones correctivas · {ev['razon_social'] or ev['nombre']}")
    gaps = list_gaps(db, eval_id)
    s = gaps_summary(gaps)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ui.kpi_card("Brechas registradas", s["brechas_total"])
    with c2:
        ui.kpi_card("Abiertas", s["brechas_abiertas"], "#F2C94C")
    with c3:
        ui.kpi_card("Vencidas", s["brechas_vencidas"], C.ESTADO_COLOR[C.NO_CUMPLE])
    with c4:
        ui.kpi_card("Cerradas", s["brechas_cerradas"], C.ESTADO_COLOR[C.CUMPLE])
    if s["brechas_vencidas"]:
        ui.alert(f"🔴 {s['brechas_vencidas']} acción(es) <b>vencida(s)</b>: la fecha de vencimiento ya pasó y no están implementadas.", "red")

    t1, t2, t3 = st.tabs(["⏳ Pendientes y vencidas", "🛠️ Registro y edición de brechas", "⚙️ Generar desde la matriz"])
    with t1:
        todo = pending_and_overdue(gaps)
        if not todo:
            st.success("No hay acciones pendientes.")
        else:
            df = pd.DataFrame([{"Código": g["codigo"], "Numeral": g["numeral"], "Descripción": g["descripcion"],
                                "Prioridad": g["prioridad"], "Acción": g["accion"], "Responsable": g["responsable"],
                                "Vencimiento": fmt_date(g["fecha_vencimiento"]), "Estado": g["estado"],
                                "Situación": situation(g)} for g in todo])
            ui.wide_dataframe(ui.style_by_color(df, "Situación", {"VENCIDA": "#D64545", "En plazo": "#2E9E4F"}))
    with t2:
        _tab_edit(db, ev, gaps)
    with t3:
        st.markdown("Crea un registro de brecha por cada requisito **NO CUMPLE** (prioridad sugerida: Alta) o "
                    "**CUMPLE PARCIALMENTE** (prioridad sugerida: Media) que todavía no tenga brecha. "
                    "Usa el texto de brecha, acción, responsable y fecha límite registrados en la matriz; las prioridades "
                    "son solo una sugerencia que usted puede cambiar.")
        if st.button("Generar brechas desde la matriz", key="gap_gen"):
            res = generate_from_matrix(db, eval_id)
            ui.flash(f"Se crearon {res['creadas']} brecha(s); {res['ya_existian']} requisito(s) ya tenían brecha.")
            ui.rerun()


def _tab_edit(db: Database, ev: dict, gaps: list[dict]) -> None:
    options = [0] + [g["id"] for g in gaps]
    if "_pending_gap_sel" in st.session_state:
        st.session_state["gap_sel"] = st.session_state.pop("_pending_gap_sel")
    if st.session_state.get("gap_sel") not in options:
        st.session_state["gap_sel"] = 0
    labels = {0: "➕ Nueva brecha"} | {g["id"]: f"{g['codigo']} – {g['numeral']} – {g['descripcion'][:60]}" for g in gaps}
    gid = st.selectbox("Brecha", options, format_func=lambda i: labels[i], key="gap_sel")
    cur = next((g for g in gaps if g["id"] == gid), {})
    default_code = cur.get("codigo") or next_gap_code(g["codigo"] for g in gaps)
    matrix_nums = sorted({r["numeral"] for r in cm.list_matrix(db, ev["id"])}, key=numeral_key)
    k = ui.vkey(f"gap_{gid}", cur)
    with st.form(f"form_{k}"):
        c1, c2, c3 = st.columns([1, 1, 1])
        codigo = c1.text_input("Código de brecha *", default_code, key=f"{k}_cod")
        numeral = c2.text_input("Numeral ISO relacionado", cur.get("numeral", ""), key=f"{k}_num",
                                help="Ej.: " + (matrix_nums[0] if matrix_nums else "4.1"))
        prioridad = c3.selectbox("Nivel de prioridad", C.PRIORIDADES,
                                 index=C.PRIORIDADES.index(cur["prioridad"]) if cur.get("prioridad") in C.PRIORIDADES else 1,
                                 key=f"{k}_pri")
        desc = st.text_area("Descripción del incumplimiento *", cur.get("descripcion", ""), height=80, key=f"{k}_desc")
        c1, c2 = st.columns(2)
        causa = c1.text_area("Causa identificada", cur.get("causa", ""), height=70, key=f"{k}_causa")
        cons = c2.text_area("Consecuencia potencial", cur.get("consecuencia", ""), height=70, key=f"{k}_cons")
        accion = st.text_area("Acción correctiva propuesta", cur.get("accion", ""), height=70, key=f"{k}_acc")
        c1, c2, c3, c4 = st.columns(4)
        resp = c1.text_input("Responsable", cur.get("responsable", ""), key=f"{k}_resp")
        with c2:
            f_ini = ui.date_input_opt("Fecha de inicio", cur.get("fecha_inicio"), f"{k}_fi")
        with c3:
            f_ven = ui.date_input_opt("Fecha de vencimiento", cur.get("fecha_vencimiento"), f"{k}_fv")
        estado = c4.selectbox("Estado de implementación", C.ESTADOS_BRECHA,
                              index=C.ESTADOS_BRECHA.index(cur["estado"]) if cur.get("estado") in C.ESTADOS_BRECHA else 0,
                              key=f"{k}_est")
        evid = st.text_area("Evidencia de cierre", cur.get("evidencia_cierre", ""), height=60, key=f"{k}_evc")
        verif = st.text_area("Verificación de eficacia", cur.get("verificacion_eficacia", ""), height=60, key=f"{k}_ver")
        sent = st.form_submit_button("💾 Guardar brecha")
    if sent:
        data = {"codigo": codigo, "numeral": numeral, "origen": cur.get("origen") or "Manual", "descripcion": desc,
                "causa": causa, "consecuencia": cons, "prioridad": prioridad, "accion": accion, "responsable": resp,
                "fecha_inicio": f_ini, "fecha_vencimiento": f_ven, "estado": estado, "evidencia_cierre": evid,
                "verificacion_eficacia": verif}
        errors = validate_gap(data, gaps, gid or None)
        if errors:
            for e in errors:
                st.error(e)
        else:
            try:
                new_id = save_gap(db, ev["id"], data, gid or None)
            except DuplicateError:
                st.error("Ya existe una brecha con ese código.")
            else:
                st.session_state["_pending_gap_sel"] = new_id
                ui.flash("Brecha guardada.")
                ui.rerun()
    if gid:
        st.markdown("---")
        ui.attachments_widget(db, ev["id"], "gap", gid, f"att_gap_{gid}")
        with st.expander("🗑 Eliminar esta brecha"):
            ok = st.checkbox("Confirmo que deseo eliminar la brecha y sus adjuntos", key=f"{k}_delok")
            if st.button("Eliminar brecha", key=f"{k}_del", disabled=not ok):
                db.delete_with_attachments("gaps", gid, "gap")
                st.session_state["_pending_gap_sel"] = 0
                ui.flash("Brecha eliminada.")
                ui.rerun()
