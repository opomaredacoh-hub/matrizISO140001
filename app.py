"""Punto de entrada de Streamlit.  Ejecutar con:  streamlit run app.py"""
import streamlit as st

from modules import constants as C

st.set_page_config(page_title=C.APP_SHORT, page_icon="🌿", layout="wide", initial_sidebar_state="expanded")

from modules import (action_plan, compliance_matrix, dashboard, document_management, legal_matrix,  # noqa: E402
                     organization, report_generator, requirements_catalog, settings_backup)
from modules import ui_common as ui  # noqa: E402
from modules.database import get_db  # noqa: E402

# Menú lateral: (etiqueta, función de render, requiere evaluación activa)
PAGES = {
    "🏠 Inicio / Dashboard": (dashboard.render, False),
    "🏢 Datos de la organización": (organization.render, False),
    "📚 Catálogo de requisitos ISO": (requirements_catalog.render, False),
    "✅ Matriz de cumplimiento documentario": (compliance_matrix.render, True),
    "🗂️ Gestión documentaria": (document_management.render, True),
    "⚖️ Matriz de requisitos legales": (legal_matrix.render, True),
    "🛠️ Brechas y plan de acción": (action_plan.render, True),
    "📄 Informes": (report_generator.render, True),
    "⚙️ Configuración y copias de seguridad": (settings_backup.render, False),
}


def main() -> None:
    ui.inject_css()
    if not ui.check_password():
        st.stop()
    try:
        db = get_db()
    except Exception as exc:  # error de conexión u otro problema de base de datos
        st.error("No se pudo abrir la base de datos. Revise la configuración (DATABASE_URL / ISO14001_DB_PATH).")
        st.exception(exc)
        st.stop()

    if not st.session_state.get("_catalog_checked"):
        try:
            warn = requirements_catalog.ensure_seeded(db)
        except Exception as exc:
            warn = f"No se pudo cargar el catálogo inicial: {exc}"
        st.session_state["_catalog_checked"] = True
        if warn:
            ui.flash(warn, "warning")

    evs = db.list_evaluations()
    ids = [e["id"] for e in evs]
    if "_pending_eval_id" in st.session_state:  # selección programática (antes de crear el widget)
        st.session_state["eval_id"] = st.session_state.pop("_pending_eval_id")
    if ids and st.session_state.get("eval_id") not in ids:
        st.session_state["eval_id"] = ids[0]
    if "_pending_nav" in st.session_state:
        st.session_state["nav"] = st.session_state.pop("_pending_nav")

    with st.sidebar:
        st.markdown("## 🌿 ISO 14001")
        st.markdown("**Cumplimiento documentario**")
        st.markdown("---")
        if ids:
            st.selectbox("Evaluación activa", ids, key="eval_id",
                         format_func=lambda i: next(f"{e['nombre']} · {e['norma']}" for e in evs if e["id"] == i))
        else:
            st.caption("Aún no hay evaluaciones.")
        page = st.radio("Menú", list(PAGES), key="nav", label_visibility="collapsed")
        st.markdown("---")
        st.caption(f"v{C.APP_VERSION} · {db.backend}")

    eval_id = st.session_state.get("eval_id") if ids else None
    render_fn, needs_eval = PAGES[page]
    ui.show_flash()
    if needs_eval and not eval_id:
        ui.banner(page.split(" ", 1)[1], "Primero cree o seleccione una evaluación")
        st.info("No hay una evaluación activa. Cree una en «Datos de la organización» o cargue datos de demostración en "
                "«Configuración y copias de seguridad».")
        return
    try:
        render_fn(db, eval_id)
    except Exception as exc:
        st.error("Ocurrió un error al mostrar esta página. Sus datos guardados no se han modificado.")
        st.exception(exc)


main()
