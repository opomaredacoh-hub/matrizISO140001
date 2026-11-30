"""Cálculos del sistema (sin dependencias de Streamlit, 100 % verificable con pruebas).

Definiciones (documentadas también en la metodología del informe):

* Requisitos registrados  = filas de la matriz que no son capítulos informativos.
* Requisitos aplicables   = registrados - NO APLICA.
* Requisitos evaluados    = CUMPLE + CUMPLE PARCIALMENTE + NO CUMPLE (los PENDIENTES se muestran aparte).
* % cumplimiento estricto = CUMPLE / evaluados x 100 (NO APLICA y PENDIENTE no entran al denominador).
* % avance ponderado      = (CUMPLE + peso x CUMPLE PARCIALMENTE) / evaluados x 100 (peso configurable).
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict
from datetime import date, datetime
from typing import Any, Iterable

from . import constants as C


# ---------------------------------------------------------------------------
# Utilidades de fecha / texto
# ---------------------------------------------------------------------------
def parse_date(value: Any) -> date | None:
    """Convierte texto ISO, dd/mm/aaaa, date o datetime a ``date``; devuelve None si está vacío o es inválido."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def fmt_date(value: Any) -> str:
    d = parse_date(value)
    return d.strftime("%d/%m/%Y") if d else ""


def pct(num: float, den: float) -> float | None:
    return round(num / den * 100.0, 1) if den else None


def fmt_pct(value: float | None) -> str:
    return "N/D" if value is None else f"{value:.1f} %"


def numeral_key(numeral: Any) -> tuple:
    """Clave de orden natural: 4.1 < 4.3 < 6.1.2 < 6.1.10 < 10.1."""
    parts = [p for p in re.split(r"[.\-\s]+", str(numeral).strip()) if p]
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in parts)


def split_numerals(text: Any) -> list[str]:
    return [p.strip() for p in re.split(r"[;,]+", str(text or "")) if p.strip()]


# ---------------------------------------------------------------------------
# Matriz
# ---------------------------------------------------------------------------
def status_of(row: dict) -> str:
    """Estado efectivo de una fila: NO APLICA gana si estado o aplicabilidad lo indican."""
    estado = row.get("estado") or C.PENDIENTE
    if estado == C.NO_APLICA or row.get("aplicabilidad") == C.APLICA_NO:
        return C.NO_APLICA
    return estado if estado in C.ESTADOS else C.PENDIENTE


def evaluable(rows: Iterable[dict]) -> list[dict]:
    """Filas que entran en los indicadores (excluye capítulos informativos)."""
    return [r for r in rows if not r.get("informativo")]


def requires_document(row: dict) -> bool:
    return str(row.get("tipo_info", "")).startswith("Obligatoria")


def compute_counts(rows: Iterable[dict]) -> dict:
    ev = evaluable(rows)
    cnt = Counter(status_of(r) for r in ev)
    total = len(ev)
    na = cnt[C.NO_APLICA]
    c, p, nc, pend = cnt[C.CUMPLE], cnt[C.PARCIAL], cnt[C.NO_CUMPLE], cnt[C.PENDIENTE]
    return {
        "total": total, "aplicables": total - na, "cumple": c, "parcial": p, "no_cumple": nc,
        "no_aplica": na, "pendiente": pend, "evaluados": c + p + nc,
    }


def compute_percentages(counts: dict, peso_parcial: float = 0.5) -> dict:
    ev = counts["evaluados"]
    peso = min(max(float(peso_parcial), 0.0), 1.0)
    return {
        "pct_cumplimiento": pct(counts["cumple"], ev),
        "pct_parcial": pct(counts["parcial"], ev),
        "pct_incumplimiento": pct(counts["no_cumple"], ev),
        "pct_ponderado": pct(counts["cumple"] + peso * counts["parcial"], ev),
        "pct_avance_evaluacion": pct(ev, counts["aplicables"]),
        "peso_parcial": peso,
    }


def chapter_of(row: dict) -> str:
    return row.get("capitulo") or "Sin capítulo"


def chapter_stats(rows: Iterable[dict], peso_parcial: float = 0.5) -> list[dict]:
    """Estadísticas por capítulo (en orden de capítulo). Omite capítulos sin requisitos evaluables."""
    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for r in sorted(evaluable(rows), key=lambda r: numeral_key(r["numeral"])):
        groups.setdefault(chapter_of(r), []).append(r)
    out = []
    for cap, rs in groups.items():
        cnt = compute_counts(rs)
        pc = compute_percentages(cnt, peso_parcial)
        out.append({"capitulo": cap, **cnt, **pc, "deficiencias": cnt["parcial"] + cnt["no_cumple"],
                    "tasa_deficiencia": pct(cnt["parcial"] + cnt["no_cumple"], cnt["evaluados"])})
    return out


def chapter_ranking(stats: list[dict]) -> list[dict]:
    """Capítulos con mayores deficiencias (NO CUMPLE + PARCIAL), de mayor a menor."""
    ranked = [s for s in stats if s["deficiencias"] > 0]
    return sorted(ranked, key=lambda s: (-s["deficiencias"], -(s["tasa_deficiencia"] or 0), s["capitulo"]))


def critical_requirements(rows: Iterable[dict]) -> list[dict]:
    """Requisitos críticos: NO CUMPLE que exigen información documentada obligatoria."""
    crit = [r for r in evaluable(rows) if status_of(r) == C.NO_CUMPLE and requires_document(r)]
    return sorted(crit, key=lambda r: numeral_key(r["numeral"]))


# ---------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------
def doc_estado(doc: dict, today: date | None = None, warn_days: int = C.DIAS_ALERTA_VENCIMIENTO) -> str:
    today = today or date.today()
    if doc.get("anulado"):
        return C.VIG_OBSOLETO
    if not parse_date(doc.get("fecha_aprobacion")):
        return C.VIG_PEND_APROB
    rev = parse_date(doc.get("fecha_proxima_revision"))
    if rev is None:
        return C.VIG_VIGENTE
    if rev < today:
        return C.VIG_VENCIDO
    if (rev - today).days <= warn_days:
        return C.VIG_PROXIMO
    return C.VIG_VIGENTE


def doc_missing_fields(doc: dict, n_attachments: int = 0) -> list[str]:
    """Campos que hacen que un documento figure como 'incompleto'."""
    missing = []
    if not str(doc.get("version", "")).strip():
        missing.append("versión")
    if not str(doc.get("responsable", "")).strip():
        missing.append("responsable")
    if not parse_date(doc.get("fecha_proxima_revision")) and not doc.get("anulado"):
        missing.append("fecha de próxima revisión")
    if not split_numerals(doc.get("requisitos_iso")):
        missing.append("requisitos ISO relacionados")
    if n_attachments <= 0:
        missing.append("archivo adjunto")
    return missing


def enrich_documents(docs: Iterable[dict], attachment_counts: dict[int, int] | None = None,
                     today: date | None = None) -> list[dict]:
    attachment_counts = attachment_counts or {}
    out = []
    for d in docs:
        e = dict(d)
        e["estado_vigencia"] = doc_estado(d, today)
        e["n_adjuntos"] = attachment_counts.get(d["id"], 0)
        e["faltantes"] = doc_missing_fields(d, e["n_adjuntos"])
        out.append(e)
    return out


def missing_documents(rows: Iterable[dict], docs: Iterable[dict]) -> list[dict]:
    """Requisitos aplicables que exigen información documentada y no tienen documento asociado.

    Un requisito se considera cubierto si la fila declara un documento existente o si algún documento
    registrado (no obsoleto) lo menciona en 'requisitos ISO relacionados'.
    """
    covered: set[str] = set()
    for d in docs:
        if not d.get("anulado"):
            covered.update(split_numerals(d.get("requisitos_iso")))
    missing = []
    for r in evaluable(rows):
        if not requires_document(r) or status_of(r) == C.NO_APLICA:
            continue
        has_doc = bool(str(r.get("documento_existente", "")).strip()) or r["numeral"] in covered
        if not has_doc:
            missing.append(r)
    return sorted(missing, key=lambda r: numeral_key(r["numeral"]))


def document_kpis(rows: list[dict], docs_enriched: list[dict]) -> dict:
    estados = Counter(d["estado_vigencia"] for d in docs_enriched)
    return {
        "docs_registrados": len(docs_enriched),
        "docs_faltantes": len(missing_documents(rows, docs_enriched)),
        "docs_desactualizados": estados[C.VIG_VENCIDO],
        "docs_vigentes": estados[C.VIG_VIGENTE] + estados[C.VIG_PROXIMO],
        "docs_proximos": estados[C.VIG_PROXIMO],
        "docs_pend_aprobacion": estados[C.VIG_PEND_APROB],
        "docs_obsoletos": estados[C.VIG_OBSOLETO],
        "docs_incompletos": sum(1 for d in docs_enriched if d["faltantes"] and d["estado_vigencia"] != C.VIG_OBSOLETO
                                and set(d["faltantes"]) & {"versión", "responsable", "fecha de próxima revisión"}),
    }


# ---------------------------------------------------------------------------
# Brechas / plan de acción
# ---------------------------------------------------------------------------
def gap_is_open(gap: dict) -> bool:
    return gap.get("estado") in C.ESTADOS_BRECHA_ABIERTOS


def gap_is_overdue(gap: dict, today: date | None = None) -> bool:
    today = today or date.today()
    due = parse_date(gap.get("fecha_vencimiento"))
    return bool(gap_is_open(gap) and due and due < today)


def gaps_summary(gaps: list[dict], today: date | None = None) -> dict:
    return {
        "brechas_total": len(gaps),
        "brechas_abiertas": sum(1 for g in gaps if gap_is_open(g)),
        "brechas_vencidas": sum(1 for g in gaps if gap_is_overdue(g, today)),
        "brechas_cerradas": sum(1 for g in gaps if g.get("estado") == C.G_CERRADA),
    }


def next_gap_code(existing_codes: Iterable[str]) -> str:
    nums = []
    for c in existing_codes:
        m = re.fullmatch(r"BR-(\d+)", str(c).strip())
        if m:
            nums.append(int(m.group(1)))
    return f"BR-{(max(nums) + 1) if nums else 1:03d}"


# ---------------------------------------------------------------------------
# Requisitos legales
# ---------------------------------------------------------------------------
def legal_kpis(legal_rows: Iterable[dict]) -> dict:
    cnt = Counter((r.get("estado") if r.get("estado") in C.ESTADOS else C.PENDIENTE) for r in legal_rows)
    c, p, nc, na, pend = cnt[C.CUMPLE], cnt[C.PARCIAL], cnt[C.NO_CUMPLE], cnt[C.NO_APLICA], cnt[C.PENDIENTE]
    ev = c + p + nc
    return {
        "legal_total": c + p + nc + na + pend, "legal_cumple": c, "legal_parcial": p, "legal_no_cumple": nc,
        "legal_no_aplica": na, "legal_pendiente": pend, "legal_evaluados": ev,
        "legal_pct_cumplimiento": pct(c, ev),
    }


# ---------------------------------------------------------------------------
# Paquete de indicadores
# ---------------------------------------------------------------------------
def compute_all(rows: list[dict], docs_enriched: list[dict], gaps: list[dict], legal: list[dict],
                peso_parcial: float = 0.5, today: date | None = None) -> dict:
    counts = compute_counts(rows)
    out = {**counts, **compute_percentages(counts, peso_parcial)}
    out.update(document_kpis(rows, docs_enriched))
    out.update(gaps_summary(gaps, today))
    out.update(legal_kpis(legal))
    out["requisitos_criticos"] = len(critical_requirements(rows))
    return out
