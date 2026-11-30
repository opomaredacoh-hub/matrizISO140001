"""Utilidades de interfaz compartidas por todas las páginas."""
from __future__ import annotations

import time
from datetime import date
from typing import Any

import streamlit as st

from . import constants as C
from .database import get_secret
from .metrics import fmt_date, parse_date
from .security import fmt_size, validate_upload, verify_password

CSS = f"""
<style>
:root {{ --verde-oscuro:{C.COLOR_VERDE_OSCURO}; --verde:{C.COLOR_VERDE}; --gris:{C.COLOR_GRIS_CLARO}; --azul:{C.COLOR_AZUL_OSCURO}; }}
[data-testid="stSidebar"] {{ background: linear-gradient(180deg, {C.COLOR_VERDE_OSCURO} 0%, #0f3d22 100%); }}
[data-testid="stSidebar"] * {{ color: #FFFFFF !important; }}
[data-testid="stSidebar"] [data-baseweb="select"] * {{ color: #1f2937 !important; }}
[data-testid="stSidebar"] hr {{ border-color: rgba(255,255,255,.25); }}
h1, h2, h3 {{ color: {C.COLOR_VERDE_OSCURO}; }}
.app-banner {{ background: linear-gradient(90deg, {C.COLOR_VERDE_OSCURO}, {C.COLOR_VERDE}); color:#fff; padding:18px 24px;
   border-radius:10px; margin-bottom:14px; }}
.app-banner h2 {{ color:#fff; margin:0 0 4px 0; font-size:1.35rem; }}
.app-banner p {{ margin:0; opacity:.92; font-size:.92rem; }}
.kpi-card {{ background:{C.COLOR_GRIS_CLARO}; border-left:6px solid {C.COLOR_VERDE}; border-radius:8px; padding:12px 14px; }}
.kpi-card .v {{ font-size:1.7rem; font-weight:700; color:{C.COLOR_VERDE_OSCURO}; line-height:1.1; }}
.kpi-card .l {{ font-size:.8rem; color:#4b5563; }}
.badge {{ display:inline-block; padding:2px 10px; border-radius:12px; font-size:.78rem; font-weight:600; }}
.alert-box {{ border-radius:8px; padding:10px 14px; margin:4px 0; font-size:.92rem; }}
.alert-red {{ background:#FDECEC; border-left:5px solid #D64545; color:#7a1d1d; }}
.alert-amber {{ background:#FFF6DB; border-left:5px solid #F2C94C; color:#5c4800; }}
.alert-blue {{ background:#E7F0FD; border-left:5px solid #2F80ED; color:{C.COLOR_AZUL_OSCURO}; }}
.alert-green {{ background:{C.COLOR_VERDE_CLARO}; border-left:5px solid {C.COLOR_VERDE}; color:{C.COLOR_VERDE_OSCURO}; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def banner(title: str, subtitle: str = "") -> None:
    sub = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(f'<div class="app-banner"><h2>{title}</h2>{sub}</div>', unsafe_allow_html=True)


def alert(text: str, kind: str = "blue") -> None:
    st.markdown(f'<div class="alert-box alert-{kind}">{text}</div>', unsafe_allow_html=True)


def kpi_card(label: str, value: Any, color: str | None = None) -> None:
    style = f' style="border-left-color:{color}"' if color else ""
    st.markdown(f'<div class="kpi-card"{style}><div class="v">{value}</div><div class="l">{label}</div></div>',
                unsafe_allow_html=True)


def badge(text: str, color: str, text_color: str = "#FFFFFF") -> str:
    return f'<span class="badge" style="background:{color};color:{text_color}">{text}</span>'


def estado_badge(estado: str) -> str:
    return badge(estado, C.ESTADO_COLOR.get(estado, "#999"), C.ESTADO_TEXT_COLOR.get(estado, "#fff"))


# ---------------------------------------------------------------------------
# Compatibilidad entre versiones de Streamlit
# ---------------------------------------------------------------------------
def rerun() -> None:
    if hasattr(st, "rerun"):
        st.rerun()
    else:  # pragma: no cover - versiones antiguas
        st.experimental_rerun()


def wide_dataframe(data, **kwargs):
    """st.dataframe a todo el ancho, compatible con versiones nuevas y antiguas de Streamlit."""
    try:
        return st.dataframe(data, width="stretch", hide_index=True, **kwargs)
    except Exception:
        return st.dataframe(data, use_container_width=True, hide_index=True, **kwargs)


def wide_plotly(fig, **kwargs):
    try:
        return st.plotly_chart(fig, width="stretch", **kwargs)
    except Exception:
        return st.plotly_chart(fig, use_container_width=True, **kwargs)


def style_by_color(df, column: str, colors: dict[str, str], text_colors: dict[str, str] | None = None):
    """Devuelve un Styler que colorea ``column`` según ``colors``; si falla, devuelve el DataFrame."""
    text_colors = text_colors or {}

    def paint(v):
        bg = colors.get(v)
        if not bg:
            return ""
        return f"background-color: {bg}; color: {text_colors.get(v, '#FFFFFF')}; font-weight: 600"
    try:
        styler = df.style
        fn = getattr(styler, "map", None) or styler.applymap
        return fn(paint, subset=[column])
    except Exception:
        return df


def style_estado(df, column: str = "Estado"):
    return style_by_color(df, column, C.ESTADO_COLOR, C.ESTADO_TEXT_COLOR)


# ---------------------------------------------------------------------------
# Mensajes entre recargas, navegación y selección de evaluación
# ---------------------------------------------------------------------------
def flash(message: str, kind: str = "success") -> None:
    st.session_state.setdefault("_flash", []).append((kind, message))


def show_flash() -> None:
    for kind, msg in st.session_state.pop("_flash", []):
        {"success": st.success, "error": st.error, "warning": st.warning}.get(kind, st.info)(msg)


def goto(page: str) -> None:
    st.session_state["_pending_nav"] = page
    rerun()


def select_evaluation(eval_id: int) -> None:
    st.session_state["_pending_eval_id"] = eval_id


# ---------------------------------------------------------------------------
# Entradas
# ---------------------------------------------------------------------------
def date_input_opt(label: str, value: Any, key: str, **kwargs) -> str:
    """Fecha opcional: devuelve 'AAAA-MM-DD' o '' si se deja vacía."""
    d = parse_date(value)
    try:
        res = st.date_input(label, value=d, key=key, format="DD/MM/YYYY", **kwargs)
    except TypeError:  # versiones sin parámetro format
        res = st.date_input(label, value=d, key=key, **kwargs)
    if isinstance(res, (list, tuple)):
        res = res[0] if res else None
    return res.isoformat() if isinstance(res, date) else ""


def clean(text: Any) -> str:
    return str(text or "").strip()


def vkey(prefix: str, rec: dict | None) -> str:
    """Clave de widgets versionada con la fecha de actualización del registro.

    Streamlit ignora el valor por defecto de un widget que ya tiene estado. Si el registro cambia por otra vía
    (importación de Excel, vínculo de documento, restauración), la clave cambia y el formulario se rellena de nuevo
    con los datos vigentes, en lugar de mostrar (y volver a guardar) valores obsoletos.
    """
    upd = (rec or {}).get("updated_at", "")
    return f"{prefix}-{upd}" if upd else prefix


# ---------------------------------------------------------------------------
# Adjuntos
# ---------------------------------------------------------------------------
def attachments_widget(db, evaluation_id: int, owner_type: str, owner_id: int, key: str) -> int:
    """Lista, descarga, elimina y agrega adjuntos de un registro. Devuelve la cantidad de adjuntos."""
    items = db.list_attachments(owner_type=owner_type, owner_id=owner_id)
    st.markdown(f"**Archivos adjuntos / evidencias ({len(items)})**")
    for a in items:
        c1, c2, c3 = st.columns([6, 2, 1])
        c1.write(f"📎 {a['filename']} · {fmt_size(a['size'])} · {fmt_date(a['uploaded_at'])}")
        full = db.get_attachment(a["id"])
        c2.download_button("Descargar", data=full["data"] if full else b"", file_name=a["filename"],
                           mime=a["mimetype"] or "application/octet-stream", key=f"{key}_dl_{a['id']}")
        if c3.button("🗑", key=f"{key}_del_{a['id']}", help="Eliminar este adjunto"):
            db.delete("attachments", a["id"])
            flash("Adjunto eliminado.")
            rerun()
    n_saved = st.session_state.get(f"{key}_n", 0)  # al guardar se cambia la clave: vacía el cargador y evita duplicados
    up_key = f"{key}_up" if n_saved == 0 else f"{key}_up{n_saved}"
    up = st.file_uploader("Adjuntar evidencia (PDF, Office, imagen, texto)", key=up_key)
    if up is not None and st.button("Guardar adjunto", key=f"{key}_save"):
        data = up.getvalue()
        ok, msg, name, mime = validate_upload(up.name, data)
        if not ok:
            st.error(msg)
        else:
            db.add_attachment(evaluation_id, owner_type, owner_id, name, mime, data)
            st.session_state[f"{key}_n"] = n_saved + 1
            flash(f"Adjunto «{name}» guardado.")
            rerun()
    return len(items)


# ---------------------------------------------------------------------------
# Acceso con contraseña (opcional)
# ---------------------------------------------------------------------------
def check_password() -> bool:
    expected = get_secret("APP_PASSWORD")
    if not expected or st.session_state.get("auth_ok"):
        return True
    banner(C.APP_SHORT, "Acceso restringido")
    with st.form("login_form"):
        pw = st.text_input("Contraseña de acceso", type="password")
        sent = st.form_submit_button("Ingresar")
    if sent:
        if verify_password(expected, pw):
            st.session_state["auth_ok"] = True
            rerun()
        else:
            time.sleep(1.0)  # frena intentos de fuerza bruta
            st.error("Contraseña incorrecta.")
    return False
