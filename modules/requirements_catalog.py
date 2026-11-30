"""Catálogo de requisitos ISO 14001 (versión 2026 y 2015).

El catálogo se carga desde ``data/requirements_catalog.xlsx`` la primera vez que se ejecuta la aplicación y
puede reemplazarse o ampliarse importando un Excel propio con la misma estructura de columnas.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from . import constants as C
from . import excel_io
from . import ui_common as ui
from .database import BASE_DIR, Database
from .metrics import numeral_key

CATALOG_FILE = BASE_DIR / "data" / "requirements_catalog.xlsx"
VALIDADO = "Validado"
PENDIENTE_VALIDACION = "Pendiente de validación"

CATALOG_COLUMNS = [
    ("norma", "Norma"), ("orden", "Orden"), ("numeral", "Numeral"), ("capitulo", "Capítulo"),
    ("requisito", "Requisito"), ("descripcion", "Descripción técnica"), ("interpretacion", "Interpretación práctica"),
    ("tipo_requisito", "Tipo de requisito"), ("tipo_info", "Tipo de información"),
    ("info_documentada", "Información documentada exigida"), ("evidencias", "Evidencias que demuestran cumplimiento"),
    ("aplicabilidad", "Aplicabilidad"), ("criterios", "Criterios de evaluación"),
    ("documentos", "Documentos que deberían existir"), ("obs_auditor", "Observaciones para el auditor"),
    ("validacion", "Estado de validación"), ("fuente", "Fuente"),
]
_ALIASES = {excel_io.normalize_header(h): f for f, h in CATALOG_COLUMNS}
_ALIASES.update({"descripcion": "descripcion", "interpretacion": "interpretacion", "capitulo": "capitulo"})


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def parse_catalog_workbook(data: bytes) -> tuple[list[dict], list[str]]:
    """Lee y valida un Excel de catálogo. Devuelve (filas_válidas, errores)."""
    headers, body, _ = excel_io.read_table(data, ["Catalogo", "Catálogo"])
    colmap = {i: _ALIASES[excel_io.normalize_header(h)] for i, h in enumerate(headers)
              if excel_io.normalize_header(h) in _ALIASES}
    needed = {"norma", "numeral", "requisito", "tipo_info"}
    if not needed <= set(colmap.values()):
        raise ValueError("Faltan columnas obligatorias: " + ", ".join(sorted(needed - set(colmap.values()))))
    rows, errors, seen = [], [], set()
    for xl_row, vals in body:
        rec = {f: ("" if i >= len(vals) or vals[i] is None else str(vals[i]).strip()) for i, f in colmap.items()}
        label = f"Fila {xl_row}"
        if not rec["norma"] or not rec["numeral"] or not rec["requisito"]:
            errors.append(f"{label}: norma, numeral y requisito son obligatorios.")
            continue
        if rec["tipo_info"] not in C.TIPOS_INFO:
            errors.append(f"{label} ({rec['numeral']}): tipo de información no válido «{rec['tipo_info']}».")
            continue
        key = (rec["norma"], rec["numeral"], rec["requisito"].casefold())
        if key in seen:
            errors.append(f"{label}: duplicado de {rec['numeral']} – {rec['requisito']} (se omite).")
            continue
        seen.add(key)
        rec.setdefault("capitulo", "")
        if not rec["capitulo"]:
            rec["capitulo"] = C.CAPITULOS.get(rec["numeral"].split(".")[0], "Otros")
        rec["tipo_requisito"] = "Informativo" if rec["tipo_info"] == C.T_INFORMATIVO else "Requisito"
        if rec.get("validacion") not in (VALIDADO, PENDIENTE_VALIDACION):
            rec["validacion"] = PENDIENTE_VALIDACION
        try:
            rec["orden"] = int(float(rec.get("orden") or 0))
        except ValueError:
            rec["orden"] = 0
        for f, _ in CATALOG_COLUMNS:
            rec.setdefault(f, "")
        rows.append(rec)
    # Orden por defecto: numeral natural dentro de cada norma
    by_norm: dict[str, list[dict]] = {}
    for r in rows:
        by_norm.setdefault(r["norma"], []).append(r)
    for rs in by_norm.values():
        if all(not r["orden"] for r in rs):
            for i, r in enumerate(sorted(rs, key=lambda r: numeral_key(r["numeral"])), start=1):
                r["orden"] = i
    return rows, errors


def import_catalog(db: Database, rows: list[dict], mode: str = "upsert") -> dict:
    """mode='upsert': agrega y actualiza por (norma, numeral, requisito). mode='replace': reemplaza las normas del archivo."""
    clean_rows = [{f: r.get(f, "" if f != "orden" else 0) for f, _ in CATALOG_COLUMNS} for r in rows]
    added = updated = 0
    if mode == "replace":
        for norma in sorted({r["norma"] for r in clean_rows}):
            db.execute("DELETE FROM catalog WHERE norma = ?", (norma,))
        added = db.insert_many("catalog", clean_rows)
        return {"agregados": added, "actualizados": 0}
    existing = {(r["norma"], r["numeral"], r["requisito"].casefold()): r["id"]
                for r in db.query("SELECT id, norma, numeral, requisito FROM catalog")}
    to_add = []
    for r in clean_rows:
        key = (r["norma"], r["numeral"], r["requisito"].casefold())
        if key in existing:
            db.update("catalog", existing[key], r)
            updated += 1
        else:
            to_add.append(r)
    added = db.insert_many("catalog", to_add)
    return {"agregados": added, "actualizados": updated}


def ensure_seeded(db: Database) -> str | None:
    """Carga el catálogo incluido en el proyecto para las ediciones que aún no tienen filas.

    Devuelve un mensaje de advertencia si el archivo no está disponible; None si todo está bien.
    """
    missing = [n for n in C.NORMAS if db.count("catalog", {"norma": n}) == 0]
    if not missing:
        return None
    if not CATALOG_FILE.exists():
        return ("No se encontró data/requirements_catalog.xlsx. Importe un catálogo desde la página "
                "«Catálogo de requisitos ISO».")
    rows, errors = parse_catalog_workbook(CATALOG_FILE.read_bytes())
    import_catalog(db, [r for r in rows if r["norma"] in missing], mode="upsert")
    return None


def list_catalog(db: Database, norma: str) -> list[dict]:
    rows = db.select("catalog", {"norma": norma}, order_by="orden")
    return rows


def catalog_norms(db: Database) -> list[str]:
    found = [r["norma"] for r in db.query("SELECT DISTINCT norma FROM catalog ORDER BY norma DESC")]
    return found or list(C.NORMAS)


def catalog_stats(rows: list[dict]) -> dict:
    return {
        "total": len(rows),
        "informativos": sum(1 for r in rows if r["tipo_info"] == C.T_INFORMATIVO),
        "pendientes_validacion": sum(1 for r in rows if r["validacion"] != VALIDADO),
        "con_info_obligatoria": sum(1 for r in rows if str(r["tipo_info"]).startswith("Obligatoria")),
    }


def catalog_to_workbook(rows: list[dict]) -> bytes:
    return excel_io.build_simple_table(
        "Catalogo", [h for _, h in CATALOG_COLUMNS],
        [[r.get(f, "") for f, _ in CATALOG_COLUMNS] for r in rows],
        [16, 7, 10, 28, 40, 70, 50, 14, 22, 50, 50, 20, 50, 40, 50, 22, 50])


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------
def render(db: Database, eval_id: int | None) -> None:
    ui.banner("Catálogo de requisitos ISO 14001",
              "Requisitos por numeral, información documentada exigida, evidencias y criterios de evaluación")
    ui.alert(C.NOTA_LEGAL_CATALOGO, "amber")
    norms = catalog_norms(db)
    default_norm = db.get_evaluation(eval_id)["norma"] if eval_id and db.get_evaluation(eval_id) else C.DEFAULT_NORMA
    idx = norms.index(default_norm) if default_norm in norms else 0
    norma = st.selectbox("Edición de la norma", norms, index=idx, key="cat_norma")
    rows = list_catalog(db, norma)
    stats = catalog_stats(rows)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ui.kpi_card("Requisitos en el catálogo", stats["total"])
    with c2:
        ui.kpi_card("Con información documentada obligatoria", stats["con_info_obligatoria"], C.COLOR_AZUL_OSCURO)
    with c3:
        ui.kpi_card("Capítulos informativos", stats["informativos"], "#9AA0A6")
    with c4:
        ui.kpi_card("Pendientes de validación", stats["pendientes_validacion"], "#F2C94C")
    if stats["pendientes_validacion"]:
        st.warning(
            f"{stats['pendientes_validacion']} de {stats['total']} requisitos están **pendientes de validación** "
            "contra una copia legítima de la norma. Para ISO 14001:2026 la numeración de los subapartados nuevos "
            "(6.1.4, 6.1.5, 6.3) proviene de fuentes secundarias. Valide cada fila (pestaña «Detalle y validación») "
            "o importe su propio catálogo oficial.")

    tab1, tab2, tab3 = st.tabs(["📋 Catálogo", "🔎 Detalle y validación", "📥 Importar / exportar"])
    with tab1:
        f1, f2, f3 = st.columns([2, 2, 3])
        caps = sorted({r["capitulo"] for r in rows}, key=lambda c: numeral_key(c.split(".")[0]))
        cap_sel = f1.multiselect("Capítulo", caps, key="cat_f_cap")
        tipo_sel = f2.multiselect("Tipo de información", C.TIPOS_INFO, key="cat_f_tipo")
        txt = f3.text_input("Buscar por numeral o palabra", key="cat_f_txt").strip().casefold()
        view = [r for r in rows
                if (not cap_sel or r["capitulo"] in cap_sel) and (not tipo_sel or r["tipo_info"] in tipo_sel)
                and (not txt or txt in r["numeral"].casefold() or txt in r["requisito"].casefold()
                     or txt in r["descripcion"].casefold())]
        df = pd.DataFrame([{"Numeral": r["numeral"], "Capítulo": r["capitulo"], "Requisito": r["requisito"],
                            "Tipo de información": r["tipo_info"], "Documentos que deberían existir": r["documentos"],
                            "Validación": r["validacion"]} for r in view])
        st.caption(f"{len(view)} requisito(s) mostrado(s)")
        if df.empty:
            st.info("No hay requisitos que coincidan con los filtros.")
        else:
            ui.wide_dataframe(df)
        with st.expander("Leyenda de tipos de información"):
            for t in C.TIPOS_INFO:
                st.markdown(f"- **{t}**: {C.TIPO_INFO_AYUDA[t]}")

    with tab2:
        if not rows:
            st.info("El catálogo está vacío.")
        else:
            labels = {r["id"]: f"{r['numeral']} – {r['requisito']}" for r in rows}
            rid = st.selectbox("Requisito", list(labels), format_func=lambda i: labels[i], key="cat_sel")
            r = next(x for x in rows if x["id"] == rid)
            st.markdown(f"**{r['capitulo']}** · {r['tipo_info']} · Validación: *{r['validacion']}*")
            for label, field in [("Descripción técnica", "descripcion"), ("Interpretación práctica", "interpretacion"),
                                 ("Información documentada exigida", "info_documentada"),
                                 ("Evidencias que demuestran cumplimiento", "evidencias"),
                                 ("Criterios de evaluación", "criterios"),
                                 ("Documentos que deberían existir", "documentos"),
                                 ("Observaciones para el auditor", "obs_auditor"), ("Aplicabilidad", "aplicabilidad"),
                                 ("Fuente", "fuente")]:
                st.markdown(f"**{label}:** {r[field] or '—'}")
            with st.form(f"cat_form_{rid}"):
                st.markdown("**Editar este requisito**")
                new_desc = st.text_area("Descripción técnica", r["descripcion"], height=120)
                new_docs = st.text_area("Documentos que deberían existir", r["documentos"], height=70)
                new_obs = st.text_area("Observaciones para el auditor", r["obs_auditor"], height=70)
                tipo = st.selectbox("Tipo de información", C.TIPOS_INFO, index=C.TIPOS_INFO.index(r["tipo_info"])
                                    if r["tipo_info"] in C.TIPOS_INFO else 3)
                val = st.selectbox("Estado de validación", [PENDIENTE_VALIDACION, VALIDADO],
                                   index=1 if r["validacion"] == VALIDADO else 0,
                                   help="Marque «Validado» solo después de cotejar con la copia oficial de la norma.")
                if st.form_submit_button("Guardar cambios del catálogo"):
                    db.update("catalog", rid, {
                        "descripcion": ui.clean(new_desc), "documentos": ui.clean(new_docs),
                        "obs_auditor": ui.clean(new_obs), "tipo_info": tipo, "validacion": val,
                        "tipo_requisito": "Informativo" if tipo == C.T_INFORMATIVO else "Requisito"})
                    ui.flash("Requisito del catálogo actualizado. Las evaluaciones existentes conservan su copia; "
                             "use «Sincronizar con catálogo» en la matriz para agregar requisitos nuevos.")
                    ui.rerun()

    with tab3:
        st.download_button("⬇ Descargar catálogo de esta edición (Excel)", data=catalog_to_workbook(rows),
                           file_name=f"catalogo_{norma.replace(' ', '_').replace(':', '')}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="cat_dl")
        st.markdown("---")
        st.markdown("**Importar un catálogo propio (Excel)**  \nUse la misma estructura de columnas del archivo descargado. "
                    "Columnas obligatorias: *Norma, Numeral, Requisito, Tipo de información*.")
        up = st.file_uploader("Archivo de catálogo (.xlsx)", type=["xlsx"], key="cat_up")
        mode = st.radio("Modo de importación", ["Agregar y actualizar (por norma + numeral + requisito)",
                                                "Reemplazar las ediciones incluidas en el archivo"], key="cat_mode")
        if up is not None:
            try:
                parsed, errors = parse_catalog_workbook(up.getvalue())
            except ValueError as exc:
                st.error(str(exc))
                parsed, errors = [], []
            if parsed:
                st.success(f"{len(parsed)} fila(s) válida(s) en el archivo.")
            for e in errors[:30]:
                st.warning(e)
            if parsed and st.button("Importar catálogo", key="cat_import_btn"):
                res = import_catalog(db, parsed, "replace" if mode.startswith("Reemplazar") else "upsert")
                ui.flash(f"Catálogo importado: {res['agregados']} agregado(s), {res['actualizados']} actualizado(s).")
                ui.rerun()
