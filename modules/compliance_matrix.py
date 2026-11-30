"""Matriz de cumplimiento documentario (módulo principal).

Reglas clave de evaluación:
* NO APLICA exige justificación escrita.
* CUMPLE exige evidencia descrita o adjunta y verificación explícita de la implementación; si el requisito
  exige información documentada obligatoria, además documento existente y verificación de vigencia y pertinencia.
  Es decir, nunca se marca CUMPLE por la sola existencia de un documento.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import constants as C
from . import excel_io
from . import ui_common as ui
from .database import Database, DuplicateError, now_iso
from .metrics import (compute_counts, evaluable, fmt_date, numeral_key, parse_date, requires_document, status_of)


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def list_matrix(db: Database, eval_id: int) -> list[dict]:
    rows = db.select("matrix", {"evaluation_id": eval_id}, order_by="orden, id")
    return sorted(rows, key=lambda r: (r["orden"], numeral_key(r["numeral"])))


def _catalog_to_row(c: dict, eval_id: int) -> dict:
    info = c["tipo_info"] == C.T_INFORMATIVO
    return {
        "evaluation_id": eval_id, "orden": c["orden"], "numeral": c["numeral"], "capitulo": c["capitulo"],
        "requisito": c["requisito"], "descripcion": c["descripcion"], "tipo_info": c["tipo_info"],
        "documento_requerido": "" if info else c["documentos"], "codigo_documental": "", "documento_existente": "",
        "version_doc": "", "fecha_aprobacion": "", "responsable": "", "ubicacion": "", "evidencia": "",
        "aplicabilidad": C.APLICA_NO if info else C.APLICA_SI,
        "estado": C.NO_APLICA if info else C.PENDIENTE,
        "justificacion_na": "Capítulo informativo: no contiene requisitos auditables." if info else "",
        "observaciones": "", "brecha": "", "accion_requerida": "", "responsable_accion": "", "fecha_limite": "",
        "verif_vigencia": 0, "verif_pertinencia": 0, "verif_implementacion": 0, "es_personalizado": 0,
        "informativo": 1 if info else 0, "updated_at": now_iso(),
    }


def sync_with_catalog(db: Database, eval_id: int, norma: str) -> int:
    """Agrega a la matriz los requisitos del catálogo que aún no estén (sin duplicar). Devuelve cuántos agregó."""
    existing = {(r["numeral"], r["requisito"].casefold()) for r in db.select("matrix", {"evaluation_id": eval_id})}
    new = [_catalog_to_row(c, eval_id) for c in db.select("catalog", {"norma": norma}, order_by="orden")
           if (c["numeral"], c["requisito"].casefold()) not in existing]
    return db.insert_many("matrix", new)


def seed_matrix(db: Database, eval_id: int, norma: str) -> int:
    return sync_with_catalog(db, eval_id, norma)


def normalize_row(row: dict) -> dict:
    """Coherencia estado/aplicabilidad: NO APLICA en cualquiera de los dos manda."""
    row = dict(row)
    if row.get("estado") == C.NO_APLICA or row.get("aplicabilidad") == C.APLICA_NO:
        row["estado"] = C.NO_APLICA
        row["aplicabilidad"] = C.APLICA_NO
    else:
        row["aplicabilidad"] = C.APLICA_SI
    return row


def validate_row(row: dict, n_attachments: int = 0) -> tuple[list[str], list[str]]:
    """Valida una fila. Devuelve (errores, advertencias)."""
    errors: list[str] = []
    warnings: list[str] = []
    estado = row.get("estado")
    if estado not in C.ESTADOS:
        errors.append(f"Estado no válido: «{estado}».")
        return errors, warnings
    for f, label in (("fecha_aprobacion", "Fecha de aprobación"), ("fecha_limite", "Fecha límite")):
        v = row.get(f)
        if v and parse_date(v) is None:
            errors.append(f"{label} no es una fecha válida.")
    if estado == C.NO_APLICA and not str(row.get("justificacion_na", "")).strip():
        errors.append("NO APLICA exige una justificación escrita.")
    if estado == C.CUMPLE:
        needs_doc = requires_document(row)
        if not (str(row.get("evidencia", "")).strip() or n_attachments > 0):
            errors.append("CUMPLE exige describir la evidencia de implementación o adjuntar un archivo.")
        if not row.get("verif_implementacion"):
            errors.append("CUMPLE exige confirmar que se verificó la evidencia de implementación.")
        if needs_doc:
            if not (str(row.get("documento_existente", "")).strip() or str(row.get("codigo_documental", "")).strip()):
                errors.append("Este requisito exige información documentada: indique el documento existente.")
            if not row.get("verif_vigencia"):
                errors.append("CUMPLE exige verificar que el documento esté vigente.")
            if not row.get("verif_pertinencia"):
                errors.append("CUMPLE exige verificar que el documento sea pertinente al requisito.")
    if estado in (C.PARCIAL, C.NO_CUMPLE) and not (str(row.get("observaciones", "")).strip()
                                                    or str(row.get("brecha", "")).strip()):
        warnings.append("Se recomienda registrar la observación o la brecha identificada para este estado.")
    return errors, warnings


def save_row(db: Database, row_id: int, changes: dict) -> tuple[bool, list[str], list[str]]:
    """Valida y guarda cambios sobre una fila existente."""
    current = db.get("matrix", row_id)
    if not current:
        return False, ["El registro ya no existe."], []
    merged = normalize_row({**current, **{k: v for k, v in changes.items() if k in C.MATRIX_EDITABLE}})
    n_att = db.count("attachments", {"owner_type": "matrix", "owner_id": row_id})
    errors, warnings = validate_row(merged, n_att)
    if errors:
        return False, errors, warnings
    payload = {k: merged[k] for k in C.MATRIX_EDITABLE}
    payload["aplicabilidad"] = merged["aplicabilidad"]
    payload["updated_at"] = now_iso()
    db.update("matrix", row_id, payload)
    return True, [], warnings


def add_custom_row(db: Database, eval_id: int, data: dict) -> tuple[bool, str]:
    numeral, req = str(data.get("numeral", "")).strip(), str(data.get("requisito", "")).strip()
    if not numeral or not req:
        return False, "Numeral y requisito son obligatorios."
    if any(r["numeral"] == numeral and r["requisito"].casefold() == req.casefold()
           for r in db.select("matrix", {"evaluation_id": eval_id})):
        return False, "Ya existe un registro con el mismo numeral y requisito."
    rows = list_matrix(db, eval_id)
    row = _catalog_to_row({"orden": max([r["orden"] for r in rows] + [0]) + 1, "numeral": numeral,
                           "capitulo": data.get("capitulo") or "Otros", "requisito": req,
                           "descripcion": data.get("descripcion", ""), "tipo_info": data.get("tipo_info", C.T_SIN_DOC),
                           "documentos": data.get("documento_requerido", "")}, eval_id)
    row["es_personalizado"] = 1
    try:
        rid = db.insert("matrix", row)
    except DuplicateError:
        return False, "Ya existe un registro con el mismo numeral y requisito."
    return True, str(rid)


def canon_estado(value: str) -> str | None:
    """Reconoce un estado sin distinguir mayúsculas ni acentos; None si no es válido."""
    key = excel_io.normalize_header(value)
    return next((e for e in C.ESTADOS if excel_io.normalize_header(e) == key), None)


def apply_import(db: Database, eval_id: int, imported: list[dict], add_new: bool = False) -> dict:
    """Aplica filas importadas desde Excel respetando las mismas validaciones del formulario."""
    existing = {(r["numeral"], r["requisito"].casefold()): r for r in db.select("matrix", {"evaluation_id": eval_id})}
    report = {"actualizados": 0, "agregados": 0, "sin_cambios": 0, "rechazados": [], "no_encontrados": []}
    for rec in imported:
        key = (rec.get("numeral", ""), rec.get("requisito", "").casefold())
        cur = existing.get(key)
        label = f"Fila {rec.get('_row')} ({rec.get('numeral')})"
        is_new = False
        if cur is None:
            if not add_new:
                report["no_encontrados"].append(f"{label}: no existe en la matriz.")
                continue
            ok, msg = add_custom_row(db, eval_id, rec)
            if not ok:
                report["rechazados"].append(f"{label}: {msg}")
                continue
            cur, is_new = db.get("matrix", int(msg)), True
        changes = {k: rec[k] for k in C.MATRIX_EDITABLE if k in rec}
        if "estado" in changes:
            if not changes["estado"]:
                del changes["estado"]  # celda vacía: se conserva el estado actual
            else:
                canon = canon_estado(changes["estado"])
                if canon is None:
                    report["rechazados"].append(f"{label}: estado no válido «{changes['estado']}».")
                    if is_new:
                        report["agregados"] += 1
                    continue
                changes["estado"] = canon
        if rec.get("aplicabilidad") == C.APLICA_NO:
            changes["estado"] = C.NO_APLICA
        if all(str(cur.get(k, "")) == str(v) for k, v in changes.items()):
            report["agregados" if is_new else "sin_cambios"] += 1
            continue
        ok, errors, _ = save_row(db, cur["id"], changes)
        if is_new:
            report["agregados"] += 1
        if ok:
            if not is_new:
                report["actualizados"] += 1
        else:
            report["rechazados"].append(f"{label}: " + " ".join(errors) + (" (el requisito se agregó sin esos cambios)" if is_new else ""))
    return report


def filter_rows(rows: list[dict], capitulos=None, estados=None, responsable="", numeral="",
                solo_pendientes=False, incluir_informativos=False) -> list[dict]:
    out = []
    for r in rows:
        if r.get("informativo") and not incluir_informativos:
            continue
        st_ = status_of(r)
        if solo_pendientes and st_ != C.PENDIENTE:
            continue
        if capitulos and r["capitulo"] not in capitulos:
            continue
        if estados and st_ not in estados:
            continue
        if responsable and responsable.casefold() not in (r["responsable"] or "").casefold() \
                and responsable.casefold() not in (r["responsable_accion"] or "").casefold():
            continue
        if numeral and numeral.casefold() not in r["numeral"].casefold() \
                and numeral.casefold() not in r["requisito"].casefold():
            continue
        out.append(r)
    return out


def sort_rows(rows: list[dict], by: str) -> list[dict]:
    if by == "Estado":
        order = {s: i for i, s in enumerate(C.ESTADOS)}
        return sorted(rows, key=lambda r: (order.get(status_of(r), 99), numeral_key(r["numeral"])))
    if by == "Responsable":
        return sorted(rows, key=lambda r: ((r["responsable"] or "~").casefold(), numeral_key(r["numeral"])))
    if by == "Fecha límite":
        return sorted(rows, key=lambda r: (r["fecha_limite"] or "9999-12-31", numeral_key(r["numeral"])))
    return sorted(rows, key=lambda r: numeral_key(r["numeral"]))


def to_display_df(rows: list[dict]) -> pd.DataFrame:
    recs = []
    for n, r in enumerate(rows, start=1):
        rec = {}
        for field, header in C.MATRIX_COLUMNS:
            if field == "n":
                rec[header] = n
            elif field in ("fecha_aprobacion", "fecha_limite"):
                rec[header] = fmt_date(r.get(field))
            elif field == "estado":
                rec[header] = status_of(r)
            else:
                rec[header] = r.get(field, "")
        recs.append(rec)
    return pd.DataFrame(recs, columns=[h for _, h in C.MATRIX_COLUMNS])


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int) -> None:
    ev = db.get_evaluation(eval_id)
    ui.banner("Matriz de cumplimiento documentario",
              f"{ev['norma']} · {ev['razon_social'] or 'Organización sin nombre'}")
    rows = list_matrix(db, eval_id)
    if not rows:
        st.info("La matriz está vacía. Se cargará desde el catálogo de la norma seleccionada.")
        if st.button("Cargar requisitos desde el catálogo", key="mx_seed"):
            n = seed_matrix(db, eval_id, ev["norma"])
            ui.flash(f"Se cargaron {n} requisitos.")
            ui.rerun()
        return

    counts = compute_counts(rows)
    cols = st.columns(6)
    for col, (label, key, color) in zip(cols, [
            ("Registrados", "total", None), ("Cumple", "cumple", C.ESTADO_COLOR[C.CUMPLE]),
            ("Parcial", "parcial", C.ESTADO_COLOR[C.PARCIAL]), ("No cumple", "no_cumple", C.ESTADO_COLOR[C.NO_CUMPLE]),
            ("No aplica", "no_aplica", C.ESTADO_COLOR[C.NO_APLICA]), ("Pendientes", "pendiente", C.ESTADO_COLOR[C.PENDIENTE])]):
        with col:
            ui.kpi_card(label, counts[key], color)

    tab_m, tab_e, tab_a, tab_x = st.tabs(["📊 Matriz", "✏️ Evaluar / editar requisito", "➕ Agregar requisito",
                                           "📥 Importar / exportar"])
    with tab_m:
        _tab_matrix(rows)
    with tab_e:
        _tab_edit(db, ev, rows)
    with tab_a:
        _tab_add(db, ev, rows)
    with tab_x:
        _tab_io(db, ev, rows)


def _tab_matrix(rows: list[dict]) -> None:
    caps = sorted({r["capitulo"] for r in evaluable(rows)}, key=lambda c: numeral_key(c.split(".")[0]))
    f1, f2, f3, f4 = st.columns([2, 2, 2, 2])
    num = f1.text_input("Buscar por numeral o requisito", key="mx_f_num")
    cap = f2.multiselect("Capítulo", caps, key="mx_f_cap")
    est = f3.multiselect("Estado de cumplimiento", C.ESTADOS, key="mx_f_est")
    resp = f4.text_input("Responsable", key="mx_f_resp")
    g1, g2, g3 = st.columns([2, 2, 4])
    solo = g1.checkbox("Solo requisitos pendientes", key="mx_f_pend")
    info = g2.checkbox("Incluir capítulos informativos", key="mx_f_info")
    orden = g3.selectbox("Ordenar por", ["Numeral", "Estado", "Responsable", "Fecha límite"], key="mx_f_ord")
    view = sort_rows(filter_rows(rows, cap, est, resp.strip(), num.strip(), solo, info), orden)
    df = to_display_df(view)
    default_cols = ["N.º", "Numeral ISO", "Requisito", "Tipo de información", "Documento existente", "Estado", "Observaciones"]
    show = st.multiselect("Columnas visibles", list(df.columns), default=default_cols, key="mx_f_cols")
    st.caption(f"{len(view)} requisito(s) mostrado(s) de {len(evaluable(rows))} registrados")
    if df.empty:
        st.info("No hay requisitos que coincidan con los filtros.")
    else:
        ui.wide_dataframe(ui.style_estado(df[show] if show else df) if (not show or "Estado" in show) else df[show])
    st.caption("🟢 Cumple · 🟡 Cumple parcialmente · 🔴 No cumple · ⚪ No aplica · 🔵 Pendiente de evaluación")


def _tab_edit(db: Database, ev: dict, rows: list[dict]) -> None:
    editable = [r for r in rows if not r.get("informativo")]
    if not editable:
        st.info("No hay requisitos evaluables.")
        return
    caps = ["(todos)"] + sorted({r["capitulo"] for r in editable}, key=lambda c: numeral_key(c.split(".")[0]))
    cap = st.selectbox("Filtrar por capítulo", caps, key="mx_e_cap")
    pool = [r for r in editable if cap == "(todos)" or r["capitulo"] == cap]
    labels = {r["id"]: f"{C.ESTADO_EMOJI[status_of(r)]} {r['numeral']} – {r['requisito']}" for r in pool}
    pending_first = st.checkbox("Mostrar primero los pendientes", value=False, key="mx_e_pf")
    ids = list(labels)
    if pending_first:
        ids.sort(key=lambda i: (status_of(next(r for r in pool if r["id"] == i)) != C.PENDIENTE))
    sel = st.selectbox("Requisito a evaluar", ids, format_func=lambda i: labels[i], key="mx_e_sel")
    row = next(r for r in pool if r["id"] == sel)
    cat = next(iter(db.query("SELECT * FROM catalog WHERE norma = ? AND numeral = ? AND requisito = ?",
                             (ev["norma"], row["numeral"], row["requisito"]))), None)

    with st.expander("📖 Qué exige este requisito (resumen técnico)", expanded=True):
        st.markdown(f"**{row['numeral']} – {row['requisito']}**  \n{row['descripcion']}")
        st.markdown(f"**Tipo de información:** {row['tipo_info']} — {C.TIPO_INFO_AYUDA.get(row['tipo_info'], '')}")
        if cat:
            st.markdown(f"**Criterios de evaluación:** {cat['criterios'] or '—'}")
            st.markdown(f"**Evidencias que lo demuestran:** {cat['evidencias'] or '—'}")
            st.markdown(f"**Observaciones para el auditor:** {cat['obs_auditor'] or '—'}")
            if cat["validacion"] != "Validado":
                st.caption("⚠️ Texto del catálogo pendiente de validación contra la norma oficial.")
        st.markdown(f"**Documento requerido:** {row['documento_requerido'] or '—'}")

    docs = db.select("documents", {"evaluation_id": ev["id"]}, order_by="codigo")
    doc_labels = {0: "(ninguno)"} | {d["id"]: f"{d['codigo']} – {d['nombre']}" for d in docs}
    k = ui.vkey(f"mxe_{row['id']}", row)
    with st.form(f"form_{k}"):
        st.markdown(f"**Estado actual:** {ui.estado_badge(status_of(row))}", unsafe_allow_html=True)
        estado = st.selectbox("Estado de cumplimiento", C.ESTADOS, index=C.ESTADOS.index(status_of(row)), key=f"{k}_estado")
        st.caption("La aplicabilidad se deriva del estado: «NO APLICA» = No aplica; cualquier otro = Aplica.")
        link = st.selectbox("Vincular documento del registro documentario (completa los campos vacíos)",
                            list(doc_labels), format_func=lambda i: doc_labels[i], key=f"{k}_link")
        c1, c2 = st.columns(2)
        codigo = c1.text_input("Código documental", row["codigo_documental"], key=f"{k}_cod")
        existente = c2.text_input("Documento existente", row["documento_existente"], key=f"{k}_exist")
        c3, c4, c5 = st.columns(3)
        version = c3.text_input("Versión", row["version_doc"], key=f"{k}_ver")
        with c4:
            f_aprob = ui.date_input_opt("Fecha de aprobación", row["fecha_aprobacion"], f"{k}_fa")
        responsable = c5.text_input("Responsable", row["responsable"], key=f"{k}_resp")
        ubic = st.text_input("Ubicación (ruta o lugar del archivo)", row["ubicacion"], key=f"{k}_ubic")
        evid = st.text_area("Evidencia que demuestra el cumplimiento", row["evidencia"], height=90, key=f"{k}_evid")
        st.markdown("**Verificación del evaluador** (necesaria para CUMPLE)")
        v1, v2, v3 = st.columns(3)
        vv = v1.checkbox("Documento vigente verificado", bool(row["verif_vigencia"]), key=f"{k}_v1")
        vp = v2.checkbox("Pertinencia verificada", bool(row["verif_pertinencia"]), key=f"{k}_v2")
        vi = v3.checkbox("Implementación verificada en campo/registros", bool(row["verif_implementacion"]), key=f"{k}_v3")
        just = st.text_area("Justificación (obligatoria si NO APLICA)", row["justificacion_na"], height=70, key=f"{k}_just")
        obs = st.text_area("Observaciones del evaluador", row["observaciones"], height=80, key=f"{k}_obs")
        brecha = st.text_area("Brecha identificada", row["brecha"], height=70, key=f"{k}_brecha")
        accion = st.text_area("Acción requerida", row["accion_requerida"], height=70, key=f"{k}_acc")
        a1, a2 = st.columns(2)
        resp_acc = a1.text_input("Responsable de la acción", row["responsable_accion"], key=f"{k}_racc")
        with a2:
            f_lim = ui.date_input_opt("Fecha límite", row["fecha_limite"], f"{k}_fl")
        saved = st.form_submit_button("💾 Guardar evaluación")
    if saved:
        d = next((x for x in docs if x["id"] == link), None) if link else None
        if d:
            codigo = codigo or d["codigo"]
            existente = existente or d["nombre"]
            version = version or d["version"]
            f_aprob = f_aprob or d["fecha_aprobacion"]
            responsable = responsable or d["responsable"]
        changes = {
            "estado": estado, "codigo_documental": ui.clean(codigo), "documento_existente": ui.clean(existente),
            "version_doc": ui.clean(version), "fecha_aprobacion": f_aprob, "responsable": ui.clean(responsable),
            "ubicacion": ui.clean(ubic), "evidencia": ui.clean(evid), "verif_vigencia": int(vv),
            "verif_pertinencia": int(vp), "verif_implementacion": int(vi), "justificacion_na": ui.clean(just),
            "observaciones": ui.clean(obs), "brecha": ui.clean(brecha), "accion_requerida": ui.clean(accion),
            "responsable_accion": ui.clean(resp_acc), "fecha_limite": f_lim,
        }
        ok, errors, warns = save_row(db, row["id"], changes)
        if ok:
            ui.flash("Evaluación guardada." + (" " + " ".join(warns) if warns else ""), "warning" if warns else "success")
            ui.rerun()
        else:
            for e in errors:
                st.error(e)

    st.markdown("---")
    ui.attachments_widget(db, ev["id"], "matrix", row["id"], f"att_mx_{row['id']}")
    st.caption("Adjunte la evidencia antes de marcar CUMPLE si no la describe en el campo de texto.")
    with st.expander("🗑 Eliminar este registro de la matriz"):
        st.warning("Se eliminará el registro y sus adjuntos. Podrá recuperar los requisitos del catálogo con "
                   "«Sincronizar con catálogo».")
        ok_del = st.checkbox("Confirmo que deseo eliminar este registro", key=f"{k}_delok")
        if st.button("Eliminar registro", key=f"{k}_del", disabled=not ok_del):
            db.delete_with_attachments("matrix", row["id"], "matrix")
            ui.flash("Registro eliminado.")
            ui.rerun()


def _tab_add(db: Database, ev: dict, rows: list[dict]) -> None:
    st.markdown("**Agregar un requisito adicional** (p. ej. un requisito de la organización o un subapartado de otra edición).")
    with st.form("mx_add_form"):
        a1, a2 = st.columns([1, 3])
        numeral = a1.text_input("Numeral *")
        requisito = a2.text_input("Requisito *")
        caps = sorted({r["capitulo"] for r in rows})
        capitulo = st.selectbox("Capítulo", caps + ["Otros"])
        desc = st.text_area("Descripción", height=80)
        tipo = st.selectbox("Tipo de información", [t for t in C.TIPOS_INFO if t != C.T_INFORMATIVO], index=3)
        doc_req = st.text_input("Documento requerido")
        sent = st.form_submit_button("Agregar a la matriz")
    if sent:
        ok, msg = add_custom_row(db, ev["id"], {"numeral": numeral, "requisito": requisito, "capitulo": capitulo,
                                                "descripcion": desc, "tipo_info": tipo, "documento_requerido": doc_req})
        if ok:
            ui.flash("Requisito agregado.")
            ui.rerun()
        else:
            st.error(msg)
    st.markdown("---")
    if st.button("🔄 Sincronizar con catálogo (agrega requisitos faltantes, sin duplicar)", key="mx_sync"):
        n = sync_with_catalog(db, ev["id"], ev["norma"])
        ui.flash(f"Sincronización completa: {n} requisito(s) agregado(s).")
        ui.rerun()


def _tab_io(db: Database, ev: dict, rows: list[dict]) -> None:
    st.download_button("⬇ Descargar matriz completa (Excel)", data=excel_io.build_matrix_workbook(rows),
                       file_name=f"matriz_cumplimiento_{ev['id']}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="mx_dl")
    st.caption("El Excel incluye todas las columnas de la matriz y puede editarse y reimportarse. "
               "Para el libro con resumen, gráficos de capítulos y demás hojas use la página «Informes».")
    st.markdown("---")
    st.markdown("**Importar evaluación desde Excel**  \nSe actualizan las filas que coincidan por *Numeral ISO + Requisito*. "
                "Se aplican las mismas reglas del formulario (p. ej. CUMPLE exige evidencia y verificaciones).")
    up = st.file_uploader("Archivo Excel (.xlsx) exportado por este sistema", type=["xlsx"], key="mx_up")
    add_new = st.checkbox("Agregar como requisitos adicionales las filas que no existan en la matriz", key="mx_up_new")
    if up is not None:
        try:
            imported, errs = excel_io.parse_matrix_workbook(up.getvalue())
        except ValueError as exc:
            st.error(str(exc))
            return
        st.info(f"{len(imported)} fila(s) leída(s) del archivo.")
        for e in errs[:20]:
            st.warning(e)
        if imported and st.button("Aplicar importación", key="mx_apply"):
            rep = apply_import(db, ev["id"], imported, add_new)
            msg = (f"Importación finalizada: {rep['actualizados']} actualizada(s), {rep['agregados']} agregada(s), "
                   f"{rep['sin_cambios']} sin cambios.")
            ui.flash(msg)
            st.session_state["mx_import_report"] = rep
            ui.rerun()
    rep = st.session_state.get("mx_import_report")
    if rep and (rep["rechazados"] or rep["no_encontrados"]):
        with st.expander(f"Detalle de filas no aplicadas ({len(rep['rechazados']) + len(rep['no_encontrados'])})", expanded=True):
            for m in rep["rechazados"] + rep["no_encontrados"]:
                st.write("• " + m)
