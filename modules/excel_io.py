"""Importación y exportación de Excel con openpyxl.

El libro exportado incluye una hoja 'Resumen' cuyas cifras son FÓRMULAS que leen la hoja 'Matriz';
así el Excel se recalcula si el usuario edita estados o el peso del cumplimiento parcial.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime
from typing import Any, Sequence

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import constants as C
from .metrics import fmt_date, gap_is_open, gap_is_overdue, numeral_key, parse_date

MAX_EXCEL_BYTES = 15 * 1024 * 1024
FONT = "Arial"
HEAD_FILL = PatternFill("solid", start_color="14532D")
SUB_FILL = PatternFill("solid", start_color="E8F5E9")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------
def normalize_header(text: Any) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def to_iso_date(value: Any) -> str:
    """Devuelve 'AAAA-MM-DD' o '' si está vacío; lanza ValueError si no es una fecha reconocible."""
    if value is None or str(value).strip() == "":
        return ""
    d = parse_date(value)
    if d is None:
        raise ValueError(f"fecha no válida: {value!r}")
    return d.isoformat()


def parse_bool(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    return 1 if normalize_header(value) in {"si", "s", "1", "true", "x", "yes", "verdadero"} else 0


def read_table(data: bytes, sheet_candidates: Sequence[str]) -> tuple[list[str], list[tuple[int, list]], str]:
    """Lee la primera hoja que coincida con ``sheet_candidates`` (o la primera hoja del libro)."""
    if len(data) > MAX_EXCEL_BYTES:
        raise ValueError("El archivo Excel supera el tamaño máximo permitido (15 MB).")
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("No se pudo leer el archivo. Verifique que sea un Excel (.xlsx) válido.") from exc
    wanted = {normalize_header(n) for n in sheet_candidates}
    ws = next((w for w in wb.worksheets if normalize_header(w.title) in wanted), wb.worksheets[0])
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        raise ValueError("La hoja está vacía.")
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    body = [(i + 2, list(r)) for i, r in enumerate(rows[1:]) if any(v not in (None, "") for v in r)]
    return headers, body, ws.title


def _alias_map(pairs: Sequence[tuple[str, str]], extra: dict[str, str] | None = None) -> dict[str, str]:
    m = {normalize_header(h): f for f, h in pairs}
    m.update({normalize_header(k): v for k, v in (extra or {}).items()})
    return m


MATRIX_ALIASES = _alias_map(C.MATRIX_COLUMNS + C.MATRIX_EXTRA_COLUMNS, {
    "numeral": "numeral", "n": "n", "no": "n", "justificacion no aplica": "justificacion_na",
    "justificacion": "justificacion_na",
})
MATRIX_DATE_FIELDS = ("fecha_aprobacion", "fecha_limite")
MATRIX_BOOL_FIELDS = ("verif_vigencia", "verif_pertinencia", "verif_implementacion")

LEGAL_COLUMNS = [
    ("norma_legal", "Norma legal"), ("codigo", "Código o número de norma"), ("articulo", "Artículo aplicable"),
    ("entidad", "Entidad emisora"), ("descripcion", "Descripción de la obligación"),
    ("actividad", "Actividad relacionada"), ("evidencia", "Evidencia de cumplimiento"),
    ("responsable", "Responsable"), ("fecha_evaluacion", "Fecha de evaluación"),
    ("estado", "Estado de cumplimiento"), ("observaciones", "Observaciones"),
    ("acciones_pendientes", "Acciones pendientes"), ("fuente", "Fuente de referencia"),
    ("vigencia_verificada", "Vigencia verificada"),
]
LEGAL_ALIASES = _alias_map(LEGAL_COLUMNS, {"estado": "estado", "norma": "norma_legal", "codigo": "codigo"})


def _parse(data: bytes, sheets: Sequence[str], aliases: dict[str, str], date_fields: Sequence[str],
           bool_fields: Sequence[str]) -> tuple[list[dict], list[str]]:
    headers, body, _ = read_table(data, sheets)
    colmap = {i: aliases[normalize_header(h)] for i, h in enumerate(headers) if normalize_header(h) in aliases}
    if not colmap:
        raise ValueError("No se reconocieron encabezados. Use la plantilla exportada por el sistema.")
    out, errors = [], []
    for xl_row, vals in body:
        rec: dict[str, Any] = {"_row": xl_row}
        for i, field in colmap.items():
            v = vals[i] if i < len(vals) else None
            if field in date_fields:
                try:
                    rec[field] = to_iso_date(v)
                except ValueError as exc:
                    errors.append(f"Fila {xl_row}: {field} – {exc}")
                    rec[field] = ""
            elif field in bool_fields:
                rec[field] = parse_bool(v)
            else:
                rec[field] = "" if v is None else str(v).strip()
        out.append(rec)
    return out, errors


def parse_matrix_workbook(data: bytes) -> tuple[list[dict], list[str]]:
    rows, errors = _parse(data, ["Matriz"], MATRIX_ALIASES, MATRIX_DATE_FIELDS, MATRIX_BOOL_FIELDS)
    rows = [r for r in rows if r.get("numeral") or r.get("requisito")]
    return rows, errors


def parse_legal_workbook(data: bytes) -> tuple[list[dict], list[str]]:
    rows, errors = _parse(data, ["Requisitos legales", "Legal"], LEGAL_ALIASES, ("fecha_evaluacion",),
                          ("vigencia_verificada",))
    return [r for r in rows if r.get("norma_legal")], errors


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------
def _style_header(ws, ncols: int, row: int = 1) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = Font(name=FONT, bold=True, color="FFFFFF", size=10)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        cell.border = BORDER


def _style_body(ws, first_row: int, last_row: int, ncols: int) -> None:
    for r in range(first_row, last_row + 1):
        for c in range(1, ncols + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = Font(name=FONT, size=9)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.border = BORDER


def _widths(ws, widths: Sequence[float]) -> None:
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _fill_estado(cell, estado: str) -> None:
    color = C.ESTADO_COLOR.get(estado)
    if color:
        cell.fill = PatternFill("solid", start_color=color.lstrip("#"))
        cell.font = Font(name=FONT, size=9, bold=True, color=C.ESTADO_TEXT_COLOR[estado].lstrip("#"))


def _sheet_table(wb: Workbook, title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]],
                 widths: Sequence[float], estado_col: int | None = None, date_cols: Sequence[int] = ()) -> Any:
    ws = wb.create_sheet(title)
    ws.append(list(headers))
    for r in rows:
        ws.append(list(r))
    _style_header(ws, len(headers))
    _style_body(ws, 2, len(rows) + 1, len(headers))
    for r in range(2, len(rows) + 2):
        for c in date_cols:
            ws.cell(row=r, column=c).number_format = "dd/mm/yyyy"
        if estado_col:
            cell = ws.cell(row=r, column=estado_col)
            _fill_estado(cell, str(cell.value))
    _widths(ws, widths)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    ws.row_dimensions[1].height = 32
    return ws


def _d(value: Any) -> date | str:
    d = parse_date(value)
    return d if d else ""


def matrix_to_records(rows: Sequence[dict]) -> list[list[Any]]:
    """Convierte filas de la matriz a listas en el orden de columnas exportadas."""
    out = []
    for n, r in enumerate(sorted(rows, key=lambda r: numeral_key(r["numeral"])), start=1):
        rec = []
        for field, _ in C.MATRIX_COLUMNS + C.MATRIX_EXTRA_COLUMNS:
            if field == "n":
                rec.append(n)
            elif field in MATRIX_DATE_FIELDS:
                rec.append(_d(r.get(field)))
            elif field in MATRIX_BOOL_FIELDS or field == "informativo":
                rec.append("Sí" if r.get(field) else "No")
            else:
                rec.append(r.get(field, ""))
        out.append(rec)
    return out


def build_matrix_workbook(rows: Sequence[dict], title: str = "Matriz de cumplimiento") -> bytes:
    """Libro mínimo con la hoja 'Matriz' + 'Leyenda' (para exportar/reimportar)."""
    wb = Workbook()
    wb.remove(wb.active)
    _write_matrix_sheet(wb, rows)
    _write_legend_sheet(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _write_matrix_sheet(wb: Workbook, rows: Sequence[dict]):
    headers = [h for _, h in C.MATRIX_COLUMNS + C.MATRIX_EXTRA_COLUMNS]
    fields = [f for f, _ in C.MATRIX_COLUMNS + C.MATRIX_EXTRA_COLUMNS]
    records = matrix_to_records(rows)
    widths = [6, 10, 34, 50, 22, 28, 14, 28, 9, 13, 20, 24, 34, 12, 24, 34, 34, 34, 20, 13, 28, 30, 11, 11, 12, 11]
    ws = _sheet_table(wb, "Matriz", headers, records, widths, estado_col=fields.index("estado") + 1,
                      date_cols=[fields.index(f) + 1 for f in MATRIX_DATE_FIELDS])
    last = max(len(records) + 1, 2)
    est_col = get_column_letter(fields.index("estado") + 1)
    ap_col = get_column_letter(fields.index("aplicabilidad") + 1)
    dv1 = DataValidation(type="list", formula1='"' + ",".join(C.ESTADOS) + '"', allow_blank=False)
    dv2 = DataValidation(type="list", formula1=f'"{C.APLICA_SI},{C.APLICA_NO}"', allow_blank=False)
    ws.add_data_validation(dv1)
    ws.add_data_validation(dv2)
    dv1.add(f"{est_col}2:{est_col}{last}")
    dv2.add(f"{ap_col}2:{ap_col}{last}")
    return ws


def _write_legend_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Leyenda")
    lines = [
        ("LEYENDA E INSTRUCCIONES DE IMPORTACIÓN", True),
        ("Hoja 'Matriz': edite solo las columnas de evaluación (documento, evidencia, estado, observaciones, brecha, acción, fechas).", False),
        ("La aplicación identifica cada fila por 'Numeral ISO' + 'Requisito'; no modifique esas dos columnas.", False),
        ("Estados válidos: " + " | ".join(C.ESTADOS), False),
        ("NO APLICA exige texto en 'Justificación (No aplica)'.", False),
        ("CUMPLE exige: evidencia descrita y 'Verif. implementación' = Sí; si el requisito exige información "
         "documentada obligatoria, además documento existente, 'Verif. vigencia' = Sí y 'Verif. pertinencia' = Sí. "
         "No se acepta CUMPLE por la sola existencia de un documento.", False),
        ("Fechas: AAAA-MM-DD o DD/MM/AAAA. Columnas 'Verif.' e 'Informativo': Sí / No.", False),
        ("Las filas con 'Informativo' = Sí (capítulos 1 a 3) no entran en los indicadores.", False),
    ]
    for i, (t, bold) in enumerate(lines, start=1):
        c = ws.cell(row=i, column=1, value=t)
        c.font = Font(name=FONT, size=10, bold=bold)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 140


def build_workbook(ctx: dict) -> bytes:
    """Libro completo de la evaluación. ``ctx`` proviene de report_generator.build_context()."""
    ev = ctx["evaluation"]
    rows = ctx["matrix"]
    wb = Workbook()
    resumen = wb.active
    resumen.title = "Resumen"
    mws = _write_matrix_sheet(wb, rows)
    n = len(rows)
    last = max(n + 1, 2)
    fields = [f for f, _ in C.MATRIX_COLUMNS + C.MATRIX_EXTRA_COLUMNS]

    def rng(field: str) -> str:
        col = get_column_letter(fields.index(field) + 1)
        return f"Matriz!${col}$2:${col}${last}"

    est, inf, cap = rng("estado"), rng("informativo"), rng("capitulo")

    # ----- Resumen -----
    ws = resumen
    ws["A1"] = "INFORME DE CUMPLIMIENTO DOCUMENTARIO – " + ev["norma"]
    ws["A1"].font = Font(name=FONT, size=14, bold=True, color="14532D")
    info = [
        ("Organización", ev.get("razon_social", "")), ("RUC", ev.get("ruc", "")),
        ("Alcance del SGA", ev.get("alcance_sga", "")), ("Evaluador", ev.get("evaluador", "")),
        ("Fecha de evaluación", fmt_date(ev.get("fecha_evaluacion"))),
        ("Periodo", f"{fmt_date(ev.get('periodo_inicio'))} a {fmt_date(ev.get('periodo_fin'))}"),
        ("Generado", ctx["generated_at"]),
    ]
    for i, (k, v) in enumerate(info, start=3):
        ws.cell(row=i, column=1, value=k).font = Font(name=FONT, bold=True, size=10)
        ws.cell(row=i, column=2, value=v).font = Font(name=FONT, size=10)
        ws.cell(row=i, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    r0 = 3 + len(info) + 1  # fila del encabezado de indicadores
    ws.cell(row=r0, column=1, value="Indicador")
    ws.cell(row=r0, column=2, value="Valor")
    ws.cell(row=r0, column=3, value="Cálculo / nota")
    _style_header(ws, 3, r0)
    peso_row = r0 + 1
    ws.cell(row=peso_row, column=1, value="Peso del cumplimiento parcial (0 a 1) – editable")
    ws.cell(row=peso_row, column=2, value=float(ev.get("peso_parcial", 0.5)))
    ws.cell(row=peso_row, column=2).font = Font(name=FONT, size=10, color="0000FF")
    ws.cell(row=peso_row, column=2).fill = PatternFill("solid", start_color="FFFF00")
    ws.cell(row=peso_row, column=3, value="Dato ingresado por el evaluador (celda amarilla).")
    ws.cell(row=peso_row, column=2).number_format = "0.00"
    r = peso_row + 1

    def put(label: str, formula: str, note: str, fmt: str = "0"):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=formula).number_format = fmt
        ws.cell(row=r, column=3, value=note)
        r += 1
        return r - 1

    rt = put("Total de requisitos registrados", f'=COUNTIF({inf},"No")', "Excluye capítulos informativos")
    rc = put("Requisitos CUMPLE", f'=COUNTIFS({est},"{C.CUMPLE}",{inf},"No")', "")
    rp = put("Requisitos CUMPLE PARCIALMENTE", f'=COUNTIFS({est},"{C.PARCIAL}",{inf},"No")', "")
    rn = put("Requisitos NO CUMPLE", f'=COUNTIFS({est},"{C.NO_CUMPLE}",{inf},"No")', "")
    rna = put("Requisitos NO APLICA", f'=COUNTIFS({est},"{C.NO_APLICA}",{inf},"No")', "Excluidos del denominador")
    rpe = put("Requisitos PENDIENTES DE EVALUACIÓN", f'=COUNTIFS({est},"{C.PENDIENTE}",{inf},"No")',
              "Se muestran aparte; no se cuentan como cumplidos")
    ra = put("Requisitos aplicables", f"=B{rt}-B{rna}", "Registrados - No aplica")
    re_ = put("Requisitos aplicables evaluados", f"=B{rc}+B{rp}+B{rn}", "Cumple + Parcial + No cumple")
    put("% cumplimiento estricto", f'=IF(B{re_}=0,"N/D",B{rc}/B{re_})', "Cumple / aplicables evaluados", "0.0%")
    put("% cumplimiento parcial", f'=IF(B{re_}=0,"N/D",B{rp}/B{re_})', "Parcial / aplicables evaluados", "0.0%")
    put("% incumplimiento", f'=IF(B{re_}=0,"N/D",B{rn}/B{re_})', "No cumple / aplicables evaluados", "0.0%")
    put("% avance ponderado", f'=IF(B{re_}=0,"N/D",(B{rc}+B{peso_row}*B{rp})/B{re_})',
        "(Cumple + peso x Parcial) / aplicables evaluados", "0.0%")
    put("% avance de la evaluación", f'=IF(B{ra}=0,"N/D",B{re_}/B{ra})', "Evaluados / aplicables", "0.0%")
    k = ctx["kpis"]
    ws.cell(row=r, column=1, value="Indicadores documentarios (calculados por el sistema al generar el informe)").font = \
        Font(name=FONT, bold=True, size=10)
    r += 1
    for label, key in [("Documentos faltantes", "docs_faltantes"), ("Documentos desactualizados (vencidos)", "docs_desactualizados"),
                       ("Documentos vigentes", "docs_vigentes"), ("Documentos pendientes de aprobación", "docs_pend_aprobacion"),
                       ("Brechas abiertas", "brechas_abiertas"), ("Brechas vencidas", "brechas_vencidas")]:
        ws.cell(row=r, column=1, value=label)
        ws.cell(row=r, column=2, value=k[key])
        ws.cell(row=r, column=3, value="Valor calculado a la fecha de generación")
        r += 1
    _style_body(ws, r0 + 1, r - 1, 3)
    ws.cell(row=peso_row, column=2).font = Font(name=FONT, size=10, color="0000FF")
    ws.cell(row=peso_row, column=2).fill = PatternFill("solid", start_color="FFFF00")
    _widths(ws, [52, 34, 60])
    for rr in range(3, 3 + len(info)):
        ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=3)

    # ----- Por capítulo (fórmulas) -----
    wc = wb.create_sheet("Por capítulo")
    heads = ["Capítulo", "Registrados", "Cumple", "Parcial", "No cumple", "No aplica", "Pendiente", "% cumplimiento estricto"]
    wc.append(heads)
    chapters = [s["capitulo"] for s in ctx["chapter_stats"]]
    for i, capname in enumerate(chapters, start=2):
        wc.cell(row=i, column=1, value=capname)
        wc.cell(row=i, column=2, value=f'=COUNTIFS({cap},A{i},{inf},"No")')
        for j, st in enumerate([C.CUMPLE, C.PARCIAL, C.NO_CUMPLE, C.NO_APLICA, C.PENDIENTE], start=3):
            wc.cell(row=i, column=j, value=f'=COUNTIFS({cap},A{i},{est},"{st}",{inf},"No")')
        wc.cell(row=i, column=8, value=f'=IF(C{i}+D{i}+E{i}=0,"N/D",C{i}/(C{i}+D{i}+E{i}))').number_format = "0.0%"
    _style_header(wc, len(heads))
    _style_body(wc, 2, len(chapters) + 1, len(heads))
    for i in range(2, len(chapters) + 2):
        wc.cell(row=i, column=8).number_format = "0.0%"
    _widths(wc, [36, 12, 10, 10, 11, 11, 11, 22])

    # ----- Documentos -----
    docs = [[d["codigo"], d["nombre"], d["tipo"], d["version"], _d(d["fecha_elaboracion"]), _d(d["fecha_aprobacion"]),
             d["responsable"], _d(d["fecha_proxima_revision"]), d["estado_vigencia"], d["requisitos_iso"],
             d["n_adjuntos"], "; ".join(d["faltantes"]), d["observaciones"]] for d in ctx["docs"]]
    _sheet_table(wb, "Documentos", ["Código", "Nombre", "Tipo", "Versión", "Fecha de elaboración", "Fecha de aprobación",
                                    "Responsable", "Próxima revisión", "Estado de vigencia", "Requisitos ISO",
                                    "Adjuntos", "Datos faltantes", "Observaciones"], docs,
                 [14, 36, 18, 9, 14, 14, 20, 14, 18, 18, 9, 28, 30], date_cols=(5, 6, 8))
    # ----- Legal -----
    legal = []
    for l in ctx["legal"]:
        legal.append([l["norma_legal"], l["codigo"], l["articulo"], l["entidad"], l["descripcion"], l["actividad"],
                      l["evidencia"], l["responsable"], _d(l["fecha_evaluacion"]), l["estado"], l["observaciones"],
                      l["acciones_pendientes"], l["fuente"], "Sí" if l["vigencia_verificada"] else "No"])
    _sheet_table(wb, "Requisitos legales", [h for _, h in LEGAL_COLUMNS], legal,
                 [28, 16, 12, 20, 40, 24, 30, 18, 14, 22, 30, 30, 28, 12], estado_col=10, date_cols=(9,))
    # ----- Brechas -----
    today = ctx["today"]
    gaps = []
    for g in ctx["gaps"]:
        situacion = ("Cerrada/verificada" if not gap_is_open(g) else ("VENCIDA" if gap_is_overdue(g, today) else "En plazo"))
        gaps.append([g["codigo"], g["numeral"], g["origen"], g["descripcion"], g["causa"], g["consecuencia"], g["prioridad"],
                     g["accion"], g["responsable"], _d(g["fecha_inicio"]), _d(g["fecha_vencimiento"]), g["estado"],
                     situacion, g["evidencia_cierre"], g["verificacion_eficacia"]])
    _sheet_table(wb, "Brechas", ["Código", "Numeral ISO", "Origen", "Descripción del incumplimiento", "Causa", "Consecuencia",
                                 "Prioridad", "Acción correctiva", "Responsable", "Inicio", "Vencimiento", "Estado",
                                 "Situación", "Evidencia de cierre", "Verificación de eficacia"], gaps,
                 [10, 10, 12, 40, 28, 28, 10, 36, 18, 12, 12, 14, 16, 28, 28], date_cols=(10, 11))
    _write_legend_sheet(wb)
    wb.move_sheet("Matriz", offset=-(wb.sheetnames.index("Matriz") - 1))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_simple_table(title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]],
                       widths: Sequence[float] | None = None) -> bytes:
    """Exportación genérica de una tabla (catálogo, legal, etc.)."""
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_table(wb, title[:31], headers, rows, widths or [22] * len(headers))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
