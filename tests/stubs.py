"""Sustitutos mínimos de ``streamlit`` y ``plotly`` para ejecutar pruebas en entornos donde no están instalados.

NO reemplazan una prueba real con Streamlit: solo permiten ejecutar el código de cada página para detectar
errores de nombres, tipos y flujos. Si Streamlit y Plotly están instalados, ``install()`` no hace nada.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from contextlib import contextmanager


class RerunException(BaseException):
    pass


class StopException(BaseException):
    pass


class _Ctx:
    """Contexto (columna, pestaña, formulario...). Delega los widgets en el Streamlit simulado."""

    def __init__(self, st=None):
        self._st = st

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self._st, name) if self._st is not None else _noop


def _noop(*a, **k):
    return _Ctx()


class _State(dict):
    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError as e:
            raise AttributeError(k) from e

    def __setattr__(self, k, v):
        self[k] = v


class _UploadedFile:
    def __init__(self, name, data):
        self.name, self._data, self.size, self.type = name, data, len(data), "application/octet-stream"

    def getvalue(self):
        return self._data


class FakeStreamlit(types.ModuleType):
    """Registra llamadas; ``press`` define qué botones devuelven True y ``uploads`` los archivos subidos."""

    def __init__(self):
        super().__init__("streamlit")
        self.session_state = _State()
        self.secrets = {}
        self.press: set[str] = set()
        self.uploads: dict[str, _UploadedFile] = {}
        self.overrides: dict[str, object] = {}
        self.calls: list[str] = []
        self.errors: list[str] = []
        self.sidebar = _Ctx(self)

    # ---- widgets --------------------------------------------------------
    def _val(self, key, default):
        if key is not None and key in self.overrides:
            return self.overrides[key]
        return default

    def text_input(self, label, value="", key=None, **k):
        return self._val(key, value)

    text_area = text_input

    def number_input(self, label, min_value=None, max_value=None, value=0, step=None, key=None, **k):
        return self._val(key, value)

    def selectbox(self, label, options, index=0, key=None, format_func=str, **k):
        options = list(options)
        if key in self.overrides:
            return self.overrides[key]
        if key is not None and key in self.session_state and self.session_state[key] in options:
            return self.session_state[key]
        return options[index] if options else None

    def multiselect(self, label, options, default=None, key=None, **k):
        return self._val(key, list(default or []))

    def radio(self, label, options, index=0, key=None, **k):
        options = list(options)
        if key in self.overrides:
            return self.overrides[key]
        if key is not None and key in self.session_state and self.session_state[key] in options:
            return self.session_state[key]
        return options[index]

    def checkbox(self, label, value=False, key=None, **k):
        return self._val(key, value)

    def slider(self, label, min_value=0, max_value=1, value=0, step=None, key=None, **k):
        return self._val(key, value)

    def date_input(self, label, value=None, key=None, **k):
        return self._val(key, value)

    def button(self, label, key=None, **k):
        return (key in self.press) or (label in self.press)

    def form_submit_button(self, label, **k):
        return label in self.press

    def download_button(self, label, data=None, **k):
        return False

    def file_uploader(self, label, key=None, **k):
        return self.uploads.get(key)

    # ---- layout ---------------------------------------------------------
    def columns(self, spec, **k):
        n = spec if isinstance(spec, int) else len(spec)
        return [_Ctx(self) for _ in range(n)]

    def tabs(self, labels):
        return [_Ctx(self) for _ in labels]

    def form(self, *a, **k):
        return _Ctx(self)

    def expander(self, *a, **k):
        return _Ctx(self)

    def spinner(self, *a, **k):
        return _Ctx(self)

    def container(self, *a, **k):
        return _Ctx(self)

    # ---- mensajes: se registran para que las pruebas detecten fallos ocultos --
    def error(self, msg="", *a, **k):
        self.errors.append(str(msg))

    def exception(self, exc, *a, **k):
        raise exc  # una excepción de página nunca debe pasar desapercibida en las pruebas

    # ---- control --------------------------------------------------------
    def rerun(self):
        raise RerunException()

    def stop(self):
        raise StopException()

    def set_page_config(self, *a, **k):
        return None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _noop


def make_uploaded(name: str, data: bytes) -> _UploadedFile:
    return _UploadedFile(name, data)


class _Any:
    """Objeto que acepta cualquier llamada (para plotly.graph_objects)."""

    def __init__(self, *a, **k):
        self.args, self.kwargs = a, k

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: _Any(*a, **k)


_FAKE: "FakeStreamlit | None" = None


def _available(name: str) -> bool:
    if name in sys.modules and getattr(sys.modules[name], "__spec__", 1) is not None:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ImportError):
        return False


def install() -> "FakeStreamlit | None":
    """Instala los sustitutos si Streamlit/Plotly no están disponibles. Es idempotente; devuelve el simulado (o None)."""
    global _FAKE
    if _FAKE is not None:
        return _FAKE
    if not _available("streamlit"):
        _FAKE = FakeStreamlit()
        sys.modules["streamlit"] = _FAKE
    if not _available("plotly"):
        plotly = types.ModuleType("plotly")
        go = types.ModuleType("plotly.graph_objects")
        for name in ("Figure", "Pie", "Bar", "Indicator", "Scatter"):
            setattr(go, name, type(name, (_Any,), {}))
        plotly.graph_objects = go
        sys.modules["plotly"], sys.modules["plotly.graph_objects"] = plotly, go
    return _FAKE
