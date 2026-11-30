"""Configuración, copias de seguridad, restauración, datos de demostración y estado de seguridad."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from . import constants as C
from . import demo_data
from . import ui_common as ui
from .database import BACKUP_TABLES, Database, DatabaseError, get_secret
from .security import max_upload_bytes


def render(db: Database, eval_id: int | None) -> None:
    ui.banner("Configuración y copias de seguridad", "Almacenamiento, respaldo, restauración y datos de demostración")
    t1, t2, t3, t4 = st.tabs(["💾 Copias de seguridad", "🗄️ Base de datos y seguridad", "🧪 Datos de demostración",
                              "🗑️ Eliminar evaluación"])
    with t1:
        _tab_backup(db)
    with t2:
        _tab_db(db)
    with t3:
        _tab_demo(db)
    with t4:
        _tab_delete(db, eval_id)


def _tab_backup(db: Database) -> None:
    st.markdown("**Descargar copia de seguridad**  \nIncluye todas las evaluaciones, la matriz, los documentos, la matriz legal, "
                "las brechas, el catálogo y los archivos adjuntos en un único archivo ZIP.")
    if st.button("Preparar copia de seguridad", key="bk_prepare"):
        with st.spinner("Preparando copia…"):
            st.session_state["backup_bytes"] = db.export_backup()
            st.session_state["backup_name"] = f"respaldo_iso14001_{datetime.now():%Y%m%d_%H%M%S}.zip"
    if st.session_state.get("backup_bytes"):
        st.download_button("⬇ Descargar copia de seguridad (.zip)", data=st.session_state["backup_bytes"],
                           file_name=st.session_state["backup_name"], mime="application/zip", key="bk_dl")
        st.caption(f"Copia lista: {len(st.session_state['backup_bytes']) / 1024:.0f} KB. Guárdela fuera de la aplicación.")
    st.markdown("---")
    st.markdown("**Restaurar desde una copia de seguridad**")
    up = st.file_uploader("Archivo de respaldo (.zip) creado por este sistema", type=["zip"], key="bk_up")
    mode = st.radio("Modo de restauración", [
        "Agregar como evaluaciones nuevas (no borra nada de lo existente)",
        "Reemplazar TODO el contenido actual por el de la copia"], key="bk_mode")
    replace = mode.startswith("Reemplazar")
    confirm = True
    if replace:
        st.warning("Se borrarán todas las evaluaciones, documentos, brechas, adjuntos y el catálogo actuales.")
        confirm = st.text_input("Escriba REEMPLAZAR para confirmar", key="bk_confirm").strip() == "REEMPLAZAR"
    if up is not None and st.button("Restaurar", key="bk_restore", disabled=not confirm):
        try:
            res = db.restore_backup(up.getvalue(), "replace" if replace else "append")
        except DatabaseError as exc:
            st.error(str(exc))
        else:
            st.session_state.pop("backup_bytes", None)
            ui.flash("Restauración completada: " + ", ".join(f"{k}: {v}" for k, v in res.items() if v))
            ui.rerun()


def _tab_db(db: Database) -> None:
    st.markdown(f"**Motor de base de datos:** {db.backend}  \n**Ubicación:** `{db.location}`")
    counts = pd.DataFrame([{"Tabla": t, "Registros": db.count(t)} for t in BACKUP_TABLES])
    ui.wide_dataframe(counts)
    if db.backend == "SQLite":
        st.warning(
            "Está usando **SQLite local**. En Streamlit Community Cloud el disco es temporal: los datos pueden perderse al "
            "reiniciar o volver a desplegar la aplicación. Para almacenamiento persistente configure `DATABASE_URL` "
            "(PostgreSQL/Supabase) en los *Secrets* y/o descargue copias de seguridad con frecuencia.")
    else:
        st.success("Almacenamiento persistente en PostgreSQL activo.")
    st.markdown("**Seguridad**")
    if get_secret("APP_PASSWORD"):
        st.success("El acceso está protegido con contraseña (secreto `APP_PASSWORD`).")
    else:
        st.warning("El acceso NO está protegido con contraseña. Defina el secreto `APP_PASSWORD` si la aplicación es accesible "
                   "desde Internet: todos los visitantes verían los mismos datos.")
    st.caption(f"Tamaño máximo por adjunto: {max_upload_bytes() // (1024 * 1024)} MB · Tipos permitidos: "
               f"{', '.join(sorted(C.ALLOWED_EXTENSIONS))} · Versión de la aplicación: {C.APP_VERSION}")


def _tab_demo(db: Database) -> None:
    st.markdown("Crea una evaluación con **datos totalmente ficticios** (marcados como [DEMO]) para probar la matriz, "
                "los indicadores, las brechas y la generación de informes.")
    norma = st.selectbox("Edición de la norma para la demostración", C.NORMAS, key="demo_norma")
    if st.button("Crear evaluación de demostración", key="demo_create"):
        new_id = demo_data.create_demo(db, norma)
        ui.select_evaluation(new_id)
        ui.flash("Evaluación de demostración creada y seleccionada.")
        ui.rerun()
    demos = [e for e in db.list_evaluations() if e["es_demo"]]
    if demos:
        st.markdown(f"Hay **{len(demos)}** evaluación(es) de demostración.")
        ok = st.checkbox("Confirmo que deseo eliminar todas las evaluaciones de demostración", key="demo_del_ok")
        if st.button("Eliminar datos de demostración", key="demo_del", disabled=not ok):
            for e in demos:
                db.delete_evaluation(e["id"])
            ui.flash("Datos de demostración eliminados.")
            ui.rerun()


def _tab_delete(db: Database, eval_id: int | None) -> None:
    evs = db.list_evaluations()
    if not evs:
        st.info("No hay evaluaciones.")
        return
    ids = [e["id"] for e in evs]
    sel = st.selectbox("Evaluación a eliminar", ids, index=ids.index(eval_id) if eval_id in ids else 0,
                       format_func=lambda i: next(f"{e['id']} – {e['nombre']}" for e in evs if e["id"] == i), key="del_sel")
    st.warning("Se eliminarán la matriz, los documentos, la matriz legal, las brechas y los adjuntos de esta evaluación. "
               "Esta acción no se puede deshacer; descargue antes una copia de seguridad.")
    ok = st.checkbox("Confirmo que deseo eliminar esta evaluación", key="del_ok")
    if st.button("Eliminar evaluación", key="del_btn", disabled=not ok):
        db.delete_evaluation(sel)
        ui.flash("Evaluación eliminada.")
        ui.rerun()
