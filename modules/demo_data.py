"""Conjunto de datos de DEMOSTRACIÓN. Toda la información es FICTICIA y está marcada como [DEMO].

Sirve solo para probar las funciones del sistema (cálculos, brechas, informes). No usar como evaluación real.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import action_plan as ap
from . import compliance_matrix as cm
from . import constants as C
from . import organization
from .database import Database, now_iso
from .metrics import numeral_key, requires_document

# Reparto determinista de estados para la demostración
PATTERN = [C.CUMPLE, C.CUMPLE, C.PARCIAL, C.CUMPLE, C.NO_CUMPLE, C.CUMPLE, C.PENDIENTE, C.CUMPLE, C.NO_APLICA, C.PARCIAL,
           C.CUMPLE, C.NO_CUMPLE, C.CUMPLE, C.CUMPLE, C.PENDIENTE, C.PARCIAL, C.CUMPLE, C.CUMPLE, C.NO_CUMPLE, C.CUMPLE]


def _iso(offset_days: int) -> str:
    return (date.today() + timedelta(days=offset_days)).isoformat()


def create_demo(db: Database, norma: str = C.DEFAULT_NORMA) -> int:
    ev_id = organization.create_evaluation(db, {
        "nombre": "DEMO – Evaluación de demostración (datos ficticios)", "norma": norma,
        "razon_social": "EMPRESA DEMO S.A.C. (FICTICIA)", "ruc": "00000000000", "nombre_comercial": "Demo Ambiental",
        "sector": "Manufactura (ficticio)", "actividad": "Fabricación de productos de ejemplo",
        "ubicacion": "Tacna / Tacna / Tacna (ficticio)", "direccion": "Av. Ficticia 123", "num_trabajadores": 85,
        "procesos_principales": "[DEMO] Producción, almacenamiento, mantenimiento, gestión de residuos.",
        "alcance_sga": "[DEMO] Planta ficticia de producción y almacén, incluidas las actividades de mantenimiento y residuos.",
        "responsable_sga": "Responsable Demo", "evaluador": "Evaluador Demo", "fecha_evaluacion": _iso(0),
        "periodo_inicio": _iso(-180), "periodo_fin": _iso(0), "peso_parcial": 0.5, "es_demo": 1,
    })
    rows = [r for r in cm.list_matrix(db, ev_id) if not r["informativo"]]
    for i, r in enumerate(sorted(rows, key=lambda r: numeral_key(r["numeral"]))):
        estado = PATTERN[i % len(PATTERN)]
        ch = {"estado": estado, "updated_at": now_iso()}
        if estado == C.CUMPLE:
            ch.update({"evidencia": f"[DEMO] Evidencia ficticia de implementación del requisito {r['numeral']}.",
                       "verif_implementacion": 1, "verif_vigencia": 1, "verif_pertinencia": 1,
                       "responsable": "Responsable Demo", "ubicacion": "Carpeta ficticia SGA"})
            if requires_document(r):
                ch.update({"documento_existente": f"[DEMO] Documento ficticio {r['numeral']}", "codigo_documental": f"DEMO-{r['numeral']}",
                           "version_doc": "1.0", "fecha_aprobacion": _iso(-120)})
        elif estado in (C.PARCIAL, C.NO_CUMPLE):
            falta = "[DEMO] Documento ficticio desactualizado o incompleto." if estado == C.PARCIAL else "[DEMO] No se evidencia implementación."
            ch.update({"observaciones": falta, "brecha": f"[DEMO] Brecha ficticia en el requisito {r['numeral']}.",
                       "accion_requerida": f"[DEMO] Acción ficticia para cerrar la brecha del requisito {r['numeral']}.",
                       "responsable_accion": "Responsable Demo",
                       "fecha_limite": _iso(-10) if i % 3 == 0 else _iso(45)})
            if estado == C.PARCIAL and requires_document(r):
                ch.update({"documento_existente": f"[DEMO] Documento ficticio {r['numeral']} (en revisión)",
                           "codigo_documental": f"DEMO-{r['numeral']}", "version_doc": "0.9"})
        elif estado == C.NO_APLICA:
            ch["justificacion_na"] = "[DEMO] Justificación ficticia: la actividad no forma parte del alcance."
            ch["aplicabilidad"] = C.APLICA_NO
        db.update("matrix", r["id"], ch)

    docs = [
        ("DEMO-PA-01", "[DEMO] Política ambiental", "Política ambiental", "2.0", -400, -120, "Gerencia Demo", 240, "5.2", 0),
        ("DEMO-PR-01", "[DEMO] Procedimiento de control operacional", "Procedimiento", "1.1", -300, -200, "Jefe de Operaciones Demo", -20, "8.1", 0),
        ("DEMO-PL-01", "[DEMO] Plan de contingencias", "Plan", "1.0", -100, -60, "Seguridad Demo", 15, "8.2", 0),
        ("DEMO-MT-01", "[DEMO] Matriz de aspectos e impactos", "Matriz", "3.0", -50, None, "Responsable Demo", 300, "6.1.2", 0),
        ("DEMO-IN-01", "[DEMO] Instructivo de residuos", "Instructivo", "", -90, -80, "", None, "8.1", 0),
        ("DEMO-MN-00", "[DEMO] Manual antiguo del SGA", "Manual", "0.1", -900, -800, "Gerencia Demo", -300, "4.4", 1),
    ]
    for cod, nom, tipo, ver, d_el, d_ap, resp, rev, nums, anul in docs:
        db.insert("documents", {
            "evaluation_id": ev_id, "codigo": cod, "nombre": nom, "tipo": tipo, "version": ver, "fecha_elaboracion": _iso(d_el),
            "fecha_aprobacion": _iso(d_ap) if d_ap is not None else "", "responsable": resp,
            "fecha_proxima_revision": _iso(rev) if rev is not None else "", "requisitos_iso": nums, "anulado": anul,
            "observaciones": "[DEMO] Documento ficticio.", "updated_at": now_iso()})

    legal = [
        ("NORMA LEGAL DEMO A (ficticia)", "DEMO-001", "Art. 1", "Entidad Demo", "Obligación ficticia de presentar un reporte periódico.", C.CUMPLE, 1),
        ("NORMA LEGAL DEMO B (ficticia)", "DEMO-002", "Art. 5", "Entidad Demo", "Obligación ficticia de gestionar residuos.", C.PARCIAL, 0),
        ("NORMA LEGAL DEMO C (ficticia)", "DEMO-003", "Art. 9", "Entidad Demo", "Obligación ficticia de monitoreo.", C.NO_CUMPLE, 0),
        ("NORMA LEGAL DEMO D (ficticia)", "DEMO-004", "Art. 2", "Entidad Demo", "Obligación ficticia aún no evaluada.", C.PENDIENTE, 0),
    ]
    for norma_l, cod, art, ent, desc, est, vv in legal:
        db.insert("legal", {
            "evaluation_id": ev_id, "norma_legal": norma_l, "codigo": cod, "articulo": art, "entidad": ent, "descripcion": desc,
            "actividad": "[DEMO] Actividad ficticia", "evidencia": "[DEMO] Evidencia ficticia" if est == C.CUMPLE else "",
            "responsable": "Responsable Demo", "fecha_evaluacion": _iso(-5), "estado": est,
            "observaciones": "[DEMO] Observación ficticia.", "acciones_pendientes": "" if est == C.CUMPLE else "[DEMO] Acción ficticia pendiente.",
            "fuente": "[DEMO] Fuente ficticia", "vigencia_verificada": vv, "updated_at": now_iso()})

    ap.generate_from_matrix(db, ev_id)
    gaps = ap.list_gaps(db, ev_id)
    if len(gaps) >= 3:
        db.update("gaps", gaps[1]["id"], {"estado": C.G_PROCESO, "fecha_inicio": _iso(-15), "causa": "[DEMO] Causa ficticia."})
        db.update("gaps", gaps[2]["id"], {"estado": C.G_CERRADA, "evidencia_cierre": "[DEMO] Evidencia de cierre ficticia.",
                                          "verificacion_eficacia": "[DEMO] Verificación ficticia.", "fecha_inicio": _iso(-60)})
    return ev_id
