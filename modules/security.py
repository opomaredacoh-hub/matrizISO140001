"""Medidas básicas de seguridad (sin dependencias de Streamlit)."""
from __future__ import annotations

import hmac
import mimetypes
import os
import re

from . import constants as C

_SIGNATURES = {
    "pdf": [b"%PDF"],
    "png": [b"\x89PNG"],
    "jpg": [b"\xff\xd8"], "jpeg": [b"\xff\xd8"],
    "docx": [b"PK"], "xlsx": [b"PK"], "pptx": [b"PK"],
    "doc": [b"\xd0\xcf\x11\xe0"], "xls": [b"\xd0\xcf\x11\xe0"], "ppt": [b"\xd0\xcf\x11\xe0"],
}


def safe_filename(name: str) -> str:
    """Quita rutas y caracteres de control; limita el largo."""
    name = os.path.basename(str(name).replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".")
    return name[:150] or "archivo"


def max_upload_bytes() -> int:
    try:
        from .database import get_secret
        mb = float(get_secret("MAX_UPLOAD_MB", str(C.MAX_UPLOAD_MB)) or C.MAX_UPLOAD_MB)
    except Exception:
        mb = C.MAX_UPLOAD_MB
    return int(mb * 1024 * 1024)


def validate_upload(filename: str, data: bytes, max_bytes: int | None = None) -> tuple[bool, str, str, str]:
    """Valida extensión, tamaño y firma del archivo.

    Devuelve (ok, mensaje, nombre_seguro, mimetype).
    """
    clean = safe_filename(filename)
    ext = clean.rsplit(".", 1)[-1].lower() if "." in clean else ""
    limit = max_bytes if max_bytes is not None else max_upload_bytes()
    if ext not in C.ALLOWED_EXTENSIONS:
        return False, f"Tipo de archivo no permitido (.{ext or '?'}). Permitidos: {', '.join(sorted(C.ALLOWED_EXTENSIONS))}.", clean, ""
    if not data:
        return False, "El archivo está vacío.", clean, ""
    if len(data) > limit:
        return False, f"El archivo supera el máximo de {limit // (1024 * 1024)} MB.", clean, ""
    head = data[:8]
    if ext in _SIGNATURES and not any(head.startswith(sig) for sig in _SIGNATURES[ext]):
        return False, "El contenido del archivo no corresponde a su extensión.", clean, ""
    if ext in ("txt", "csv") and b"\x00" in data[:2048]:
        return False, "El archivo de texto contiene datos binarios.", clean, ""
    mime = mimetypes.guess_type(clean)[0] or "application/octet-stream"
    return True, "OK", clean, mime


def verify_password(expected: str | None, given: str | None) -> bool:
    """Comparación en tiempo constante. Si no hay contraseña configurada, el acceso es libre."""
    if not expected:
        return True
    return hmac.compare_digest(str(given or "").encode("utf-8"), str(expected).encode("utf-8"))


def fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def validate_ruc(ruc: str, allow_demo: bool = False) -> tuple[bool, str | None]:
    """RUC peruano: 11 dígitos. Devuelve (válido, advertencia_opcional)."""
    ruc = str(ruc or "").strip()
    if allow_demo and ruc == "00000000000":
        return True, None
    if not re.fullmatch(r"\d{11}", ruc):
        return False, "El RUC debe tener exactamente 11 dígitos numéricos."
    if ruc[:2] not in {"10", "15", "16", "17", "20"}:
        return True, "El RUC no empieza con un prefijo habitual (10, 15, 16, 17 o 20); verifíquelo."
    weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    total = sum(int(d) * w for d, w in zip(ruc[:10], weights))
    check = (11 - total % 11) % 10
    if check != int(ruc[10]):
        return True, "El dígito verificador del RUC no coincide; verifique el número en SUNAT."
    return True, None
