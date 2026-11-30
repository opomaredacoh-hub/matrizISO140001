"""Gestión documentaria: registro de documentos, vigencia, alertas y vínculos con requisitos ISO."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from . import compliance_matrix as cm
from . import constants as C
from . import ui_common as ui
from .database import Database, DuplicateError, now_iso
from .metrics import (document_kpis, enrich_documents, fmt_date, missing_documents, numeral_key, parse_date,
                      split_numerals)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def attachment_counts(db: Database, eval_id: int, owner_type: str) -> dict[int, int]:
    rows = db.query("SELECT owner_id, COUNT(*) AS n FROM attachments WHERE evaluation_id = ? AND owner_type = ? "
                    "GROUP BY owner_id", (eval_id, owner_type))
    return {r["owner_id"]: int(r["n"]) for r in rows}


def list_documents(db: Database, eval_id: int, today: date | None = None) -> list[dict]:
    docs = db.select("documents", {"evaluation_id": eval_id}, order_by="codigo")
    return enrich_documents(docs, attachment_counts(db, eval_id, "document"), today)


def validate_document(data: dict, existing: list[dict], doc_id: int | None = None,
                      valid_numerals: set[str] | None = None) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    if not str(data.get("codigo", "")).strip():
        errors.append("El código del documento es obligatorio.")
    elif any(d["codigo"].strip().casefold() == data["codigo"].strip().casefold() and d["id"] != doc_id for d in existing):
        errors.append(f"Ya existe un documento con el código «{data['codigo']}» en esta evaluación.")
    if not str(data.get("nombre", "")).strip():
        errors.append("El nombre del documento es obligatorio.")
    if data.get("tipo") not in C.TIPOS_DOCUMENTO:
        errors.append("Seleccione un tipo de documento válido.")
    elab, aprob, rev = (parse_date(data.get(k)) for k in ("fecha_elaboracion", "fecha_aprobacion", "fecha_proxima_revision"))
    if elab and aprob and aprob < elab:
        errors.append("La fecha de aprobación no puede ser anterior a la de elaboración.")
    if aprob and rev and rev < aprob:
        errors.append("La fecha de próxima revisión no puede ser anterior a la de aprobación.")
    if aprob and aprob > date.today():
        errors.append("La fecha de aprobación no puede estar en el futuro.")
    if valid_numerals is not None:
        unknown = [n for n in split_numerals(data.get("requisitos_iso")) if n not in valid_numerals]
        if unknown:
            warnings.append("Numerales no presentes en la matriz: " + ", ".join(unknown))
    return errors, warnings


def save_document(db: Database, eval_id: int, data: dict, doc_id: int | None = None) -> int:
    payload = {k: data.get(k, "") for k in ("codigo", "nombre", "tipo", "version", "fecha_elaboracion", "fecha_aprobacion",
                                            "responsable", "fecha_proxima_revision", "requisitos_iso", "observaciones")}
    payload["anulado"] = int(bool(data.get("anulado")))
    payload["updated_at"] = now_iso()
    if doc_id:
        db.update("documents", doc_id, payload)
        return doc_id
    payload["evaluation_id"] = eval_id
    return db.insert("documents", payload)


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    ui.banner("Gestión documentaria", f"Registro y control de vigencia · {ev['razon_social'] or ev['nombre']}")
    docs = list_documents(db, eval_id)
    matrix = cm.list_matrix(db, eval_id)
    k = document_kpis(matrix, docs)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ui.kpi_card("Documentos registrados", k["docs_registrados"])
    with c2:
        ui.kpi_card("Vigentes", k["docs_vigentes"], C.VIG_COLOR[C.VIG_VIGENTE])
    with c3:
        ui.kpi_card("Vencidos (desactualizados)", k["docs_desactualizados"], C.VIG_COLOR[C.VIG_VENCIDO])
    with c4:
        ui.kpi_card("Faltantes (exigidos por la norma)", k["docs_faltantes"], "#F2C94C")
    if k["docs_desactualizados"]:
        ui.alert(f"🔴 {k['docs_desactualizados']} documento(s) <b>vencido(s)</b>: la fecha de próxima revisión ya pasó.", "red")
    if k["docs_proximos"]:
        ui.alert(f"🟡 {k['docs_proximos']} documento(s) <b>próximo(s) a vencer</b> en los próximos {C.DIAS_ALERTA_VENCIMIENTO} días.", "amber")
    if k["docs_pend_aprobacion"]:
        ui.alert(f"🔵 {k['docs_pend_aprobacion']} documento(s) <b>pendiente(s) de aprobación</b> (sin fecha de aprobación).", "blue")
    if k["docs_incompletos"]:
        ui.alert(f"⚠️ {k['docs_incompletos']} documento(s) con datos incompletos (versión, responsable o fecha de revisión).", "amber")

    t1, t2, t3 = st.tabs(["📑 Registro documentario", "✏️ Agregar / editar documento", "❓ Documentos faltantes"])
    with t1:
        _tab_list(docs)
    with t2:
        _tab_edit(db, ev, docs, matrix)
    with t3:
        miss = missing_documents(matrix, docs)
        st.caption("Requisitos aplicables que exigen información documentada obligatoria y no tienen documento declarado "
                   "en la matriz ni registrado aquí (con el numeral en «Requisitos ISO relacionados»).")
        if not miss:
            st.success("No se detectaron documentos faltantes.")
        else:
            ui.wide_dataframe(pd.DataFrame([{"Numeral": r["numeral"], "Requisito": r["requisito"],
                                             "Tipo de información": r["tipo_info"],
                                             "Documento requerido": r["documento_requerido"]} for r in miss]))


def _tab_list(docs: list[dict]) -> None:
    f1, f2, f3 = st.columns(3)
    tipo = f1.multiselect("Tipo", C.TIPOS_DOCUMENTO, key="doc_f_tipo")
    vig = f2.multiselect("Estado de vigencia", C.ESTADOS_VIGENCIA, key="doc_f_vig")
    txt = f3.text_input("Buscar por código o nombre", key="doc_f_txt").strip().casefold()
    view = [d for d in docs if (not tipo or d["tipo"] in tipo) and (not vig or d["estado_vigencia"] in vig)
            and (not txt or txt in d["codigo"].casefold() or txt in d["nombre"].casefold())]
    if not view:
        st.info("No hay documentos para mostrar. Registre el primero en la pestaña «Agregar / editar documento».")
        return
    df = pd.DataFrame([{
        "Código": d["codigo"], "Nombre": d["nombre"], "Tipo": d["tipo"], "Versión": d["version"],
        "Elaboración": fmt_date(d["fecha_elaboracion"]), "Aprobación": fmt_date(d["fecha_aprobacion"]),
        "Responsable": d["responsable"], "Próxima revisión": fmt_date(d["fecha_proxima_revision"]),
        "Estado de vigencia": d["estado_vigencia"], "Requisitos ISO": d["requisitos_iso"],
        "Adjuntos": d["n_adjuntos"], "Datos faltantes": ", ".join(d["faltantes"]),
    } for d in view])
    ui.wide_dataframe(ui.style_by_color(df, "Estado de vigencia", C.VIG_COLOR,
                                        {C.VIG_PROXIMO: "#3D3100"}))


def _tab_edit(db: Database, ev: dict, docs: list[dict], matrix: list[dict]) -> None:
    options = [0] + [d["id"] for d in docs]
    if "_pending_doc_sel" in st.session_state:  # Streamlit no permite cambiar un widget ya creado en la misma ejecución
        st.session_state["doc_sel"] = st.session_state.pop("_pending_doc_sel")
    if st.session_state.get("doc_sel") not in options:
        st.session_state["doc_sel"] = 0
    labels = {0: "➕ Nuevo documento"} | {d["id"]: f"{d['codigo']} – {d['nombre']}" for d in docs}
    doc_id = st.selectbox("Documento", options, format_func=lambda i: labels[i], key="doc_sel")
    cur = next((d for d in docs if d["id"] == doc_id), {})
    numerals = sorted({r["numeral"] for r in matrix if not r.get("informativo")}, key=numeral_key)
    k = ui.vkey(f"doc_{doc_id}", cur)
    with st.form(f"form_{k}"):
        c1, c2, c3 = st.columns([1, 3, 2])
        codigo = c1.text_input("Código *", cur.get("codigo", ""), key=f"{k}_cod")
        nombre = c2.text_input("Nombre del documento *", cur.get("nombre", ""), key=f"{k}_nom")
        tipo_idx = C.TIPOS_DOCUMENTO.index(cur["tipo"]) if cur.get("tipo") in C.TIPOS_DOCUMENTO else 2
        tipo = c3.selectbox("Tipo *", C.TIPOS_DOCUMENTO, index=tipo_idx, key=f"{k}_tipo")
        c1, c2, c3, c4 = st.columns(4)
        version = c1.text_input("Versión", cur.get("version", ""), key=f"{k}_ver")
        with c2:
            f_el = ui.date_input_opt("Fecha de elaboración", cur.get("fecha_elaboracion"), f"{k}_fe")
        with c3:
            f_ap = ui.date_input_opt("Fecha de aprobación", cur.get("fecha_aprobacion"), f"{k}_fa")
        with c4:
            f_rev = ui.date_input_opt("Próxima revisión", cur.get("fecha_proxima_revision"), f"{k}_fr")
        responsable = st.text_input("Responsable", cur.get("responsable", ""), key=f"{k}_resp")
        current_nums = [n for n in split_numerals(cur.get("requisitos_iso")) if n in numerals]
        extra = st.text_input("Requisitos ISO relacionados no listados (separe con comas)",
                              ", ".join(n for n in split_numerals(cur.get("requisitos_iso")) if n not in numerals),
                              key=f"{k}_extra")
        nums = st.multiselect("Requisitos ISO relacionados", numerals, default=current_nums, key=f"{k}_nums")
        anulado = st.checkbox("Documento obsoleto / anulado (no cuenta como vigente ni como cobertura)",
                              bool(cur.get("anulado")), key=f"{k}_anul")
        obs = st.text_area("Observaciones", cur.get("observaciones", ""), height=70, key=f"{k}_obs")
        sent = st.form_submit_button("💾 Guardar documento")
    if sent:
        data = {"codigo": codigo.strip(), "nombre": nombre.strip(), "tipo": tipo, "version": version.strip(),
                "fecha_elaboracion": f_el, "fecha_aprobacion": f_ap, "fecha_proxima_revision": f_rev,
                "responsable": responsable.strip(), "anulado": anulado, "observaciones": obs.strip(),
                "requisitos_iso": ", ".join(sorted(set(nums) | set(split_numerals(extra)), key=numeral_key))}
        errors, warns = validate_document(data, docs, doc_id or None, set(numerals))
        if errors:
            for e in errors:
                st.error(e)
        else:
            try:
                new_id = save_document(db, ev["id"], data, doc_id or None)
            except DuplicateError:
                st.error("Ya existe un documento con ese código.")
            else:
                st.session_state["_pending_doc_sel"] = new_id
                ui.flash("Documento guardado." + (" " + " ".join(warns) if warns else ""), "warning" if warns else "success")
                ui.rerun()
    if doc_id:
        st.markdown("---")
        ui.attachments_widget(db, ev["id"], "document", doc_id, f"att_doc_{doc_id}")
        with st.expander("🗑 Eliminar este documento"):
            ok = st.checkbox("Confirmo que deseo eliminar el documento y sus adjuntos", key=f"{k}_delok")
            if st.button("Eliminar documento", key=f"{k}_del", disabled=not ok):
                db.delete_with_attachments("documents", doc_id, "document")
                st.session_state["_pending_doc_sel"] = 0
                ui.flash("Documento eliminado.")
                ui.rerun()
