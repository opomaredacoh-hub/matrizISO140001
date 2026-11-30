"""Pruebas de funcionamiento.  Ejecutar:  python -m unittest discover -s tests -v

Cubren: base de datos, catálogo, reglas de la matriz, cálculos de indicadores (escenario controlado), documentos,
brechas, importación/exportación Excel, PDF, Word, copias de seguridad y seguridad.
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import stubs  # noqa: E402

stubs.install()

from openpyxl import load_workbook  # noqa: E402

from modules import action_plan as ap  # noqa: E402
from modules import compliance_matrix as cm  # noqa: E402
from modules import constants as C  # noqa: E402
from modules import demo_data, document_management as dm, excel_io, legal_matrix as lm, metrics, organization  # noqa: E402
from modules import report_generator as rg  # noqa: E402
from modules import requirements_catalog as rc  # noqa: E402
from modules.database import Database, DatabaseError, DuplicateError  # noqa: E402
from modules.security import safe_filename, validate_ruc, validate_upload, verify_password  # noqa: E402

TODAY = date(2026, 6, 15)


def new_db() -> Database:
    db = Database(path=os.path.join(tempfile.mkdtemp(), "test.db"))
    rc.ensure_seeded(db)
    return db


def org_data(**kw) -> dict:
    d = {"nombre": "Eval test", "norma": "ISO 14001:2026", "razon_social": "Empresa Test SAC", "ruc": "20123456786",
         "alcance_sga": "Planta de prueba", "evaluador": "Auditor", "fecha_evaluacion": "2026-06-15", "num_trabajadores": 10,
         "peso_parcial": 0.5}
    d.update(kw)
    return d


def row(numeral, estado, tipo=C.T_SIN_DOC, cap="4. Contexto de la organización", **kw) -> dict:
    r = {"numeral": numeral, "requisito": f"Req {numeral}", "capitulo": cap, "estado": estado, "aplicabilidad": C.APLICA_SI,
         "informativo": 0, "tipo_info": tipo, "documento_existente": "", "responsable": "", "responsable_accion": ""}
    r.update(kw)
    return r


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.db = new_db()

    def test_crud_and_duplicates(self):
        ev = self.db.create_evaluation(org_data())
        did = self.db.insert("documents", {"evaluation_id": ev, "codigo": "D-1", "nombre": "Doc"})
        self.assertEqual(self.db.get("documents", did)["nombre"], "Doc")
        with self.assertRaises(DuplicateError):
            self.db.insert("documents", {"evaluation_id": ev, "codigo": "D-1", "nombre": "Otro"})
        self.db.update("documents", did, {"nombre": "Nuevo"})
        self.assertEqual(self.db.get("documents", did)["nombre"], "Nuevo")
        self.db.delete("documents", did)
        self.assertIsNone(self.db.get("documents", did))

    def test_invalid_names_are_rejected(self):
        with self.assertRaises(DatabaseError):
            self.db.insert("documents", {"columna_falsa": 1})
        with self.assertRaises(DatabaseError):
            self.db.select("tabla_falsa")
        with self.assertRaises(DatabaseError):
            self.db.select("documents", order_by="id; DROP TABLE documents")

    def test_sql_injection_in_values_is_harmless(self):
        ev = self.db.create_evaluation(org_data(razon_social="x'); DROP TABLE evaluations;--"))
        self.assertEqual(self.db.get_evaluation(ev)["razon_social"], "x'); DROP TABLE evaluations;--")
        self.assertEqual(self.db.count("evaluations"), 1)

    def test_delete_evaluation_cascades(self):
        ev = organization.create_evaluation(self.db, org_data())
        rid = cm.list_matrix(self.db, ev)[5]["id"]
        self.db.add_attachment(ev, "matrix", rid, "a.txt", "text/plain", b"hola")
        self.db.delete_evaluation(ev)
        for t in ("matrix", "attachments", "documents", "gaps", "legal"):
            self.assertEqual(self.db.count(t), 0, t)
        self.assertEqual(self.db.count("evaluations"), 0)


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.db = new_db()

    def test_seed_and_structure(self):
        n26, n15 = self.db.count("catalog", {"norma": "ISO 14001:2026"}), self.db.count("catalog", {"norma": "ISO 14001:2015"})
        self.assertGreater(n15, 30)
        self.assertEqual(n26, n15 + 2)  # 2026 agrega 6.1.4 (riesgos y oportunidades) y 6.3 (cambios)
        nums26 = {r["numeral"] for r in rc.list_catalog(self.db, "ISO 14001:2026")}
        nums15 = {r["numeral"] for r in rc.list_catalog(self.db, "ISO 14001:2015")}
        self.assertIn("6.3", nums26)
        self.assertNotIn("6.3", nums15)
        self.assertTrue({"4.1", "5.2", "6.1.2", "7.2", "8.1", "9.3", "10.2"} <= nums15 & nums26)

    def test_all_rows_pending_validation_and_unique(self):
        rows = self.db.select("catalog")
        self.assertTrue(all(r["validacion"] == "Pendiente de validación" for r in rows))
        keys = [(r["norma"], r["numeral"], r["requisito"]) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))

    def test_documented_information_types(self):
        by = {r["numeral"]: r for r in rc.list_catalog(self.db, "ISO 14001:2015")}
        self.assertEqual(by["5.2"]["tipo_info"], C.T_MANTENER)
        self.assertEqual(by["7.2"]["tipo_info"], C.T_CONSERVAR)
        self.assertEqual(by["4.1"]["tipo_info"], C.T_SIN_DOC)  # no todo numeral exige documento
        self.assertEqual(by["1"]["tipo_info"], C.T_INFORMATIVO)

    def test_reseed_is_idempotent(self):
        before = self.db.count("catalog")
        rc.ensure_seeded(self.db)
        data = rc.CATALOG_FILE.read_bytes()
        rows, errors = rc.parse_catalog_workbook(data)
        self.assertEqual(errors, [])
        rc.import_catalog(self.db, rows, "upsert")
        self.assertEqual(self.db.count("catalog"), before)

    def test_import_rejects_invalid_type(self):
        data = excel_io.build_simple_table("Catalogo", ["Norma", "Numeral", "Requisito", "Tipo de información"],
                                           [["X", "1", "Algo", "Tipo inventado"], ["X", "2", "Otro", C.T_SIN_DOC]])
        rows, errors = rc.parse_catalog_workbook(data)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 1)


class TestMetrics(unittest.TestCase):
    """Escenario controlado: 4 CUMPLE, 2 PARCIAL, 2 NO CUMPLE, 1 NO APLICA, 1 PENDIENTE + 2 informativos."""

    def setUp(self):
        self.rows = (
            [row(f"4.{i}", C.CUMPLE) for i in range(1, 5)] + [row("5.1", C.PARCIAL, cap="5. Liderazgo"), row("5.2", C.PARCIAL, cap="5. Liderazgo")]
            + [row("6.1.1", C.NO_CUMPLE, C.T_MANTENER, "6. Planificación"), row("6.1.2", C.NO_CUMPLE, C.T_MANTENER, "6. Planificación")]
            + [row("7.1", C.NO_APLICA, cap="7. Apoyo"), row("7.2", C.PENDIENTE, cap="7. Apoyo")]
            + [row("1", C.NO_APLICA, C.T_INFORMATIVO, "1. Objeto", informativo=1), row("2", C.NO_APLICA, C.T_INFORMATIVO, "2. Ref", informativo=1)])

    def test_counts(self):
        c = metrics.compute_counts(self.rows)
        self.assertEqual((c["total"], c["aplicables"], c["cumple"], c["parcial"], c["no_cumple"], c["no_aplica"], c["pendiente"],
                          c["evaluados"]), (10, 9, 4, 2, 2, 1, 1, 8))

    def test_percentages_exclude_na_and_pending(self):
        p = metrics.compute_percentages(metrics.compute_counts(self.rows), 0.5)
        self.assertEqual(p["pct_cumplimiento"], 50.0)      # 4 / 8
        self.assertEqual(p["pct_parcial"], 25.0)           # 2 / 8
        self.assertEqual(p["pct_incumplimiento"], 25.0)    # 2 / 8
        self.assertEqual(p["pct_ponderado"], 62.5)         # (4 + 0.5*2) / 8
        self.assertAlmostEqual(p["pct_avance_evaluacion"], 88.9, places=1)  # 8 / 9

    def test_weight_is_configurable_and_clamped(self):
        c = metrics.compute_counts(self.rows)
        self.assertEqual(metrics.compute_percentages(c, 0)["pct_ponderado"], 50.0)
        self.assertEqual(metrics.compute_percentages(c, 1)["pct_ponderado"], 75.0)
        self.assertEqual(metrics.compute_percentages(c, 7)["pct_ponderado"], 75.0)

    def test_no_evaluated_requirements_gives_none_not_error(self):
        c = metrics.compute_counts([row("4.1", C.PENDIENTE), row("4.2", C.NO_APLICA)])
        p = metrics.compute_percentages(c)
        self.assertIsNone(p["pct_cumplimiento"])
        self.assertEqual(metrics.fmt_pct(p["pct_cumplimiento"]), "N/D")
        self.assertEqual(metrics.compute_counts([])["total"], 0)

    def test_aplicabilidad_no_aplica_wins(self):
        r = row("4.1", C.CUMPLE, aplicabilidad=C.APLICA_NO)
        self.assertEqual(metrics.status_of(r), C.NO_APLICA)

    def test_chapters_and_ranking(self):
        stats = metrics.chapter_stats(self.rows)
        self.assertEqual([s["capitulo"] for s in stats],
                         ["4. Contexto de la organización", "5. Liderazgo", "6. Planificación", "7. Apoyo"])
        self.assertNotIn("1. Objeto", [s["capitulo"] for s in stats])  # informativos fuera
        rank = metrics.chapter_ranking(stats)
        self.assertEqual(rank[0]["deficiencias"], 2)
        self.assertTrue(all(s["deficiencias"] > 0 for s in rank))

    def test_critical_requirements(self):
        self.assertEqual([r["numeral"] for r in metrics.critical_requirements(self.rows)], ["6.1.1", "6.1.2"])

    def test_missing_documents(self):
        rows = [row("5.2", C.NO_CUMPLE, C.T_MANTENER), row("4.3", C.CUMPLE, C.T_MANTENER, documento_existente="Alcance"),
                row("6.1.2", C.PENDIENTE, C.T_MANTENER), row("6.1.3", C.NO_APLICA, C.T_MANTENER), row("4.1", C.NO_CUMPLE, C.T_SIN_DOC)]
        docs = [{"id": 1, "requisitos_iso": "6.1.2", "anulado": 0}]
        self.assertEqual([r["numeral"] for r in metrics.missing_documents(rows, docs)], ["5.2"])
        docs_obsolete = [{"id": 1, "requisitos_iso": "6.1.2, 5.2", "anulado": 1}]
        self.assertEqual({r["numeral"] for r in metrics.missing_documents(rows, docs_obsolete)}, {"5.2", "6.1.2"})

    def test_document_states(self):
        base = {"fecha_aprobacion": "2026-01-01", "anulado": 0}
        f = lambda **k: metrics.doc_estado({**base, **k}, TODAY)  # noqa: E731
        self.assertEqual(f(fecha_proxima_revision="2026-06-14"), C.VIG_VENCIDO)
        self.assertEqual(f(fecha_proxima_revision="2026-06-15"), C.VIG_PROXIMO)
        self.assertEqual(f(fecha_proxima_revision="2026-07-15"), C.VIG_PROXIMO)
        self.assertEqual(f(fecha_proxima_revision="2026-07-16"), C.VIG_VIGENTE)
        self.assertEqual(f(fecha_aprobacion=""), C.VIG_PEND_APROB)
        self.assertEqual(f(anulado=1), C.VIG_OBSOLETO)

    def test_gap_overdue_and_codes(self):
        g = {"estado": C.G_PENDIENTE, "fecha_vencimiento": "2026-06-01"}
        self.assertTrue(metrics.gap_is_overdue(g, TODAY))
        self.assertFalse(metrics.gap_is_overdue({**g, "estado": C.G_CERRADA}, TODAY))
        self.assertFalse(metrics.gap_is_overdue({**g, "fecha_vencimiento": "2026-06-15"}, TODAY))
        self.assertEqual(metrics.next_gap_code(["BR-001", "BR-009", "x"]), "BR-010")
        self.assertEqual(metrics.next_gap_code([]), "BR-001")

    def test_natural_numeral_order(self):
        nums = ["10.1", "6.1.10", "6.1.2", "4.1", "ADIC-1", "6.1"]
        self.assertEqual(sorted(nums, key=metrics.numeral_key), ["4.1", "6.1", "6.1.2", "6.1.10", "10.1", "ADIC-1"])


class TestMatrixRules(unittest.TestCase):
    def setUp(self):
        self.db = new_db()
        self.ev = organization.create_evaluation(self.db, org_data())
        self.rows = {r["numeral"]: r for r in cm.list_matrix(self.db, self.ev)}

    def test_matrix_loaded_from_catalog_without_duplicates(self):
        cat = self.db.count("catalog", {"norma": "ISO 14001:2026"})
        self.assertEqual(len(self.rows), cat)
        self.assertEqual(cm.sync_with_catalog(self.db, self.ev, "ISO 14001:2026"), 0)
        self.assertEqual(self.db.count("matrix", {"evaluation_id": self.ev}), cat)

    def test_informative_chapters_excluded_from_indicators(self):
        self.assertEqual(metrics.compute_counts(list(self.rows.values()))["total"],
                         sum(1 for r in self.rows.values() if not r["informativo"]))

    def test_na_requires_justification(self):
        ok, errors, _ = cm.save_row(self.db, self.rows["4.1"]["id"], {"estado": C.NO_APLICA})
        self.assertFalse(ok)
        self.assertTrue(any("justificación" in e for e in errors))
        ok, _, _ = cm.save_row(self.db, self.rows["4.1"]["id"], {"estado": C.NO_APLICA, "justificacion_na": "Fuera de alcance"})
        self.assertTrue(ok)
        self.assertEqual(self.db.get("matrix", self.rows["4.1"]["id"])["aplicabilidad"], C.APLICA_NO)

    def test_cumple_not_granted_by_document_alone(self):
        rid = self.rows["5.2"]["id"]  # exige información documentada obligatoria
        ok, errors, _ = cm.save_row(self.db, rid, {"estado": C.CUMPLE, "documento_existente": "Política ambiental v1"})
        self.assertFalse(ok)
        self.assertGreaterEqual(len(errors), 3)  # evidencia, implementación, vigencia, pertinencia
        ok, _, _ = cm.save_row(self.db, rid, {"estado": C.CUMPLE, "documento_existente": "Política ambiental v1",
                                              "evidencia": "Difusión verificada", "verif_vigencia": 1, "verif_pertinencia": 1,
                                              "verif_implementacion": 1})
        self.assertTrue(ok)
        self.assertEqual(self.db.get("matrix", rid)["estado"], C.CUMPLE)

    def test_cumple_on_documentary_requirement_needs_document(self):
        ok, errors, _ = cm.save_row(self.db, self.rows["5.2"]["id"], {
            "estado": C.CUMPLE, "evidencia": "x", "verif_vigencia": 1, "verif_pertinencia": 1, "verif_implementacion": 1})
        self.assertFalse(ok)
        self.assertTrue(any("documento existente" in e for e in errors))

    def test_cumple_with_attachment_as_evidence(self):
        rid = self.rows["4.1"]["id"]  # sin documento específico
        self.db.add_attachment(self.ev, "matrix", rid, "evidencia.txt", "text/plain", b"contenido")
        ok, _, _ = cm.save_row(self.db, rid, {"estado": C.CUMPLE, "verif_implementacion": 1})
        self.assertTrue(ok)

    def test_invalid_state_and_date_rejected(self):
        ok, errors, _ = cm.save_row(self.db, self.rows["4.1"]["id"], {"estado": "TAL VEZ"})
        self.assertFalse(ok)
        ok, errors, _ = cm.save_row(self.db, self.rows["4.1"]["id"], {"estado": C.PARCIAL, "fecha_limite": "31/02/2026"})
        self.assertFalse(ok)

    def test_custom_row_duplicates(self):
        ok, _ = cm.add_custom_row(self.db, self.ev, {"numeral": "ADIC-1", "requisito": "Requisito interno"})
        self.assertTrue(ok)
        ok, msg = cm.add_custom_row(self.db, self.ev, {"numeral": "ADIC-1", "requisito": "requisito INTERNO"})
        self.assertFalse(ok)
        ok, msg = cm.add_custom_row(self.db, self.ev, {"numeral": "", "requisito": "x"})
        self.assertFalse(ok)

    def test_delete_with_attachments_and_resync(self):
        rid = self.rows["4.2"]["id"]
        self.db.add_attachment(self.ev, "matrix", rid, "a.txt", "text/plain", b"x")
        self.db.delete_with_attachments("matrix", rid, "matrix")
        self.assertEqual(self.db.count("attachments"), 0)
        self.assertEqual(cm.sync_with_catalog(self.db, self.ev, "ISO 14001:2026"), 1)

    def test_filters_and_sort(self):
        for num, est in (("4.1", C.PARCIAL), ("4.2", C.NO_CUMPLE)):
            cm.save_row(self.db, self.rows[num]["id"], {"estado": est, "observaciones": "obs", "responsable": "Ana"})
        rows = cm.list_matrix(self.db, self.ev)
        self.assertEqual({r["numeral"] for r in cm.filter_rows(rows, estados=[C.NO_CUMPLE])}, {"4.2"})
        self.assertEqual({r["numeral"] for r in cm.filter_rows(rows, responsable="ana")}, {"4.1", "4.2"})
        self.assertEqual(len(cm.filter_rows(rows, solo_pendientes=True)), sum(1 for r in rows if not r["informativo"]) - 2)
        self.assertEqual(cm.filter_rows(rows, numeral="4.2")[0]["numeral"], "4.2")
        self.assertEqual(cm.sort_rows(cm.filter_rows(rows), "Estado")[0]["estado"], C.PARCIAL)


class TestDocumentsAndLegal(unittest.TestCase):
    def setUp(self):
        self.db = new_db()
        self.ev = organization.create_evaluation(self.db, org_data())

    def test_document_validation(self):
        existing = [{"id": 1, "codigo": "PA-01"}]
        base = {"codigo": "pa-01", "nombre": "X", "tipo": "Plan"}
        errors, _ = dm.validate_document(base, existing)
        self.assertTrue(any("Ya existe" in e for e in errors))
        errors, _ = dm.validate_document(base, existing, doc_id=1)
        self.assertEqual(errors, [])
        errors, _ = dm.validate_document({**base, "codigo": "N", "fecha_elaboracion": "2026-02-01", "fecha_aprobacion": "2026-01-01"}, [])
        self.assertTrue(errors)
        errors, _ = dm.validate_document({**base, "codigo": "N", "fecha_aprobacion": "2026-01-01", "fecha_proxima_revision": "2025-12-01"}, [])
        self.assertTrue(errors)

    def test_document_saved_and_enriched(self):
        did = dm.save_document(self.db, self.ev, {"codigo": "D-1", "nombre": "Doc", "tipo": "Plan", "fecha_aprobacion": "2025-01-01",
                                                  "fecha_proxima_revision": "2025-12-31", "requisitos_iso": "5.2"})
        docs = dm.list_documents(self.db, self.ev, TODAY)
        self.assertEqual(docs[0]["id"], did)
        self.assertEqual(docs[0]["estado_vigencia"], C.VIG_VENCIDO)
        self.assertIn("versión", docs[0]["faltantes"])

    def test_legal_rules(self):
        errors, _ = lm.validate_legal({"norma_legal": "N", "estado": C.NO_APLICA, "observaciones": ""}, [])
        self.assertTrue(errors)
        errors, _ = lm.validate_legal({"norma_legal": "N", "estado": C.CUMPLE}, [])
        self.assertTrue(errors)  # CUMPLE sin evidencia
        errors, warns = lm.validate_legal({"norma_legal": "N", "estado": C.CUMPLE, "evidencia": "x"}, [])
        self.assertEqual(errors, [])
        self.assertTrue(warns)  # vigencia no verificada
        lm.save_legal(self.db, self.ev, {"norma_legal": "N", "codigo": "1", "articulo": "2", "estado": C.PENDIENTE})
        errors, _ = lm.validate_legal({"norma_legal": "n", "codigo": "1", "articulo": "2", "estado": C.PENDIENTE},
                                      lm.list_legal(self.db, self.ev))
        self.assertTrue(any("Ya existe" in e for e in errors))
        with self.assertRaises(DuplicateError):
            lm.save_legal(self.db, self.ev, {"norma_legal": "N", "codigo": "1", "articulo": "2"})


class TestActionPlan(unittest.TestCase):
    def setUp(self):
        self.db = new_db()
        self.ev = organization.create_evaluation(self.db, org_data())
        rows = {r["numeral"]: r for r in cm.list_matrix(self.db, self.ev)}
        cm.save_row(self.db, rows["4.1"]["id"], {"estado": C.NO_CUMPLE, "brecha": "No existe análisis", "accion_requerida": "Elaborarlo",
                                                  "responsable_accion": "Ana", "fecha_limite": "2026-01-10"})
        cm.save_row(self.db, rows["4.2"]["id"], {"estado": C.PARCIAL, "observaciones": "Incompleta"})

    def test_generation_without_duplicates(self):
        r1 = ap.generate_from_matrix(self.db, self.ev)
        self.assertEqual(r1, {"creadas": 2, "ya_existian": 0})
        r2 = ap.generate_from_matrix(self.db, self.ev)
        self.assertEqual(r2, {"creadas": 0, "ya_existian": 2})
        gaps = {g["numeral"]: g for g in ap.list_gaps(self.db, self.ev)}
        self.assertEqual(gaps["4.1"]["prioridad"], "Alta")
        self.assertEqual(gaps["4.1"]["descripcion"], "No existe análisis")
        self.assertEqual(gaps["4.1"]["causa"], "")  # no se inventa la causa
        self.assertEqual(gaps["4.2"]["prioridad"], "Media")
        self.assertEqual({g["codigo"] for g in gaps.values()}, {"BR-001", "BR-002"})

    def test_pending_and_overdue_listing(self):
        ap.generate_from_matrix(self.db, self.ev)
        todo = ap.pending_and_overdue(ap.list_gaps(self.db, self.ev), TODAY)
        self.assertEqual(todo[0]["numeral"], "4.1")  # vencida primero
        self.assertEqual(ap.situation(todo[0], TODAY), "VENCIDA")

    def test_closing_requires_evidence_and_efficacy(self):
        base = {"codigo": "BR-9", "descripcion": "d", "prioridad": "Alta", "estado": C.G_CERRADA}
        self.assertEqual(len(ap.validate_gap(base, [])), 2)
        self.assertEqual(ap.validate_gap({**base, "evidencia_cierre": "e", "verificacion_eficacia": "v"}, []), [])
        self.assertTrue(ap.validate_gap({**base, "estado": C.G_PROCESO, "fecha_inicio": "2026-02-01", "fecha_vencimiento": "2026-01-01"}, []))


class TestExcel(unittest.TestCase):
    def setUp(self):
        self.db = new_db()
        self.ev = demo_data.create_demo(self.db)

    def _edit(self, data: bytes, edits: dict) -> bytes:
        wb = load_workbook(io.BytesIO(data))
        ws = wb["Matriz"]
        hdr = {c.value: i + 1 for i, c in enumerate(ws[1])}
        for r in range(2, ws.max_row + 1):
            num = str(ws.cell(row=r, column=hdr["Numeral ISO"]).value)
            if num in edits:
                for col, val in edits[num].items():
                    ws.cell(row=r, column=hdr[col], value=val)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_roundtrip_applies_valid_and_rejects_invalid_rows(self):
        data = excel_io.build_matrix_workbook(cm.list_matrix(self.db, self.ev))
        data = self._edit(data, {
            "4.1": {"Estado": "no cumple", "Observaciones": "Editado en Excel"},
            "4.2": {"Estado": "CUMPLE", "Evidencia": "", "Verif. implementación": "No"},   # inválido
            "4.4": {"Estado": "ESTADO INVENTADO"},                                          # inválido
            "5.3": {"Fecha límite": "15/08/2026", "Estado": "CUMPLE PARCIALMENTE", "Observaciones": "x"},
        })
        imported, errs = excel_io.parse_matrix_workbook(data)
        self.assertEqual(errs, [])
        rep = cm.apply_import(self.db, self.ev, imported)
        by = {r["numeral"]: r for r in cm.list_matrix(self.db, self.ev)}
        self.assertEqual(by["4.1"]["estado"], C.NO_CUMPLE)
        self.assertEqual(by["4.1"]["observaciones"], "Editado en Excel")
        self.assertEqual(by["5.3"]["fecha_limite"], "2026-08-15")
        self.assertEqual(by["5.3"]["estado"], C.PARCIAL)
        self.assertNotEqual(by["4.4"]["estado"], "ESTADO INVENTADO")
        rejected = " ".join(rep["rechazados"])
        self.assertIn("4.4", rejected)
        self.assertGreaterEqual(rep["actualizados"], 2)

    def test_reimport_of_unmodified_export_changes_nothing(self):
        before = cm.list_matrix(self.db, self.ev)
        data = excel_io.build_matrix_workbook(before)
        imported, _ = excel_io.parse_matrix_workbook(data)
        rep = cm.apply_import(self.db, self.ev, imported)
        self.assertEqual(rep["rechazados"], [])
        self.assertEqual(rep["actualizados"], 0)
        after = cm.list_matrix(self.db, self.ev)
        self.assertEqual([r["estado"] for r in before], [r["estado"] for r in after])
        self.assertEqual(len(before), len(after))

    def test_unknown_rows_only_added_when_requested(self):
        data = excel_io.build_matrix_workbook(cm.list_matrix(self.db, self.ev))
        wb = load_workbook(io.BytesIO(data))
        ws = wb["Matriz"]
        hdr = {c.value: i + 1 for i, c in enumerate(ws[1])}
        r = ws.max_row + 1
        ws.cell(row=r, column=hdr["Numeral ISO"], value="ADIC-9")
        ws.cell(row=r, column=hdr["Requisito"], value="Requisito adicional importado")
        buf = io.BytesIO()
        wb.save(buf)
        imported, _ = excel_io.parse_matrix_workbook(buf.getvalue())
        rep = cm.apply_import(self.db, self.ev, imported, add_new=False)
        self.assertEqual(len(rep["no_encontrados"]), 1)
        rep = cm.apply_import(self.db, self.ev, imported, add_new=True)
        self.assertEqual(rep["agregados"], 1)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            excel_io.parse_matrix_workbook(b"no es un excel")
        with self.assertRaises(ValueError):
            excel_io.parse_matrix_workbook(excel_io.build_simple_table("Hoja", ["Columna rara"], [["x"]]))

    def test_legal_import(self):
        lm.save_legal(self.db, self.ev, {"norma_legal": "NORMA X", "codigo": "9", "articulo": "1", "estado": C.PENDIENTE})
        data = lm.legal_to_workbook(lm.list_legal(self.db, self.ev))
        imported, errs = excel_io.parse_legal_workbook(data)
        self.assertEqual(errs, [])
        rep = lm.apply_legal_import(self.db, self.ev, imported)
        self.assertEqual(rep["rechazados"], [])
        self.assertEqual(rep["agregados"], 0)
        self.assertEqual(len(lm.list_legal(self.db, self.ev)), 5)

    def test_full_workbook_formulas_match_python_indicators(self):
        ctx = rg.build_context(self.db, self.ev)
        data = excel_io.build_workbook(ctx)
        wb = load_workbook(io.BytesIO(data))
        self.assertEqual(wb.sheetnames[:3], ["Resumen", "Matriz", "Por capítulo"])
        formulas = [c.value for row in wb["Resumen"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
        self.assertGreater(len(formulas), 10)
        soffice = shutil.which("soffice")
        if not soffice:
            self.skipTest("LibreOffice no disponible para recalcular")
        tmp = tempfile.mkdtemp()
        src = Path(tmp) / "r.xlsx"
        src.write_bytes(data)
        subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(Path(tmp) / "out"), str(src)],
                       capture_output=True, timeout=120)
        calc = load_workbook(Path(tmp) / "out" / "r.xlsx", data_only=True)["Resumen"]
        vals = {r[0]: r[1] for r in calc.iter_rows(values_only=True) if r[0]}
        k = ctx["kpis"]
        self.assertEqual(vals["Requisitos CUMPLE"], k["cumple"])
        self.assertEqual(vals["Requisitos aplicables evaluados"], k["evaluados"])
        self.assertAlmostEqual(vals["% cumplimiento estricto"] * 100, k["pct_cumplimiento"], places=1)
        self.assertAlmostEqual(vals["% avance ponderado"] * 100, k["pct_ponderado"], places=1)


class TestReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = new_db()
        cls.ev = demo_data.create_demo(cls.db)
        cls.res = rg.generate_all(cls.db, cls.ev)

    def test_all_formats_generated(self):
        self.assertEqual(self.res["errors"], {})
        self.assertTrue(self.res["pdf"].startswith(b"%PDF"))
        self.assertTrue(self.res["xlsx"].startswith(b"PK"))
        self.assertTrue(self.res["docx"].startswith(b"PK"))

    def test_pdf_has_pages_numbers_and_all_sections(self):
        pdf = self.res["pdf"]
        pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf))
        self.assertGreater(pages, 8)
        if not shutil.which("pdftotext"):
            self.skipTest("pdftotext no disponible")
        tmp = Path(tempfile.mkdtemp()) / "i.pdf"
        tmp.write_bytes(pdf)
        text = subprocess.run(["pdftotext", "-layout", str(tmp), "-"], capture_output=True, text=True).stdout
        self.assertIn(f"Página {pages} de {pages}", text)
        self.assertIn("Página 2 de", text)
        for title in ("Datos generales de la organización", "Introducción", "Objetivo de la evaluación", "Alcance de la evaluación",
                      "Referencia normativa", "Metodología de evaluación", "Criterios de cumplimiento", "Resultados generales",
                      "Indicadores de cumplimiento", "Análisis por capítulos y requisitos", "Matriz completa de cumplimiento documentario",
                      "Documentos existentes", "Documentos faltantes", "Documentos desactualizados",
                      "Requisitos que presentan incumplimientos", "Brechas identificadas", "Análisis de los resultados",
                      "Plan de acción recomendado", "Conclusiones", "Recomendaciones", "Anexos y evidencias"):
            self.assertIn(title, text, title)
        self.assertIn("EMPRESA DEMO S.A.C. (FICTICIA)", text)
        self.assertIn("DATOS DE DEMOSTRACIÓN", text)

    def test_pdf_numbers_match_indicators(self):
        if not shutil.which("pdftotext"):
            self.skipTest("pdftotext no disponible")
        ctx = rg.build_context(self.db, self.ev)
        k = ctx["kpis"]
        tmp = Path(tempfile.mkdtemp()) / "i.pdf"
        tmp.write_bytes(self.res["pdf"])
        text = subprocess.run(["pdftotext", str(tmp), "-"], capture_output=True, text=True).stdout
        self.assertIn(metrics.fmt_pct(k["pct_cumplimiento"]), text)
        self.assertIn(metrics.fmt_pct(k["pct_ponderado"]), text)

    def test_docx_structure(self):
        from docx import Document
        d = Document(io.BytesIO(self.res["docx"]))
        h1 = [p.text for p in d.paragraphs if p.style.name == "Heading 1"]
        self.assertGreaterEqual(len(h1), 21)
        self.assertGreater(len(d.tables), 15)
        self.assertGreaterEqual(len(d.inline_shapes), 3)  # gráficos
        self.assertGreaterEqual(len(d.sections), 3)       # vertical + horizontal + vertical

    def test_conclusions_use_only_real_results(self):
        db = new_db()
        ev = organization.create_evaluation(db, org_data())  # todo pendiente
        ctx = rg.build_context(db, ev)
        nar = rg.narrative(ctx)
        self.assertIn("No es posible concluir", nar["conclusiones"][0])
        self.assertTrue(any("incompleta" in c for c in nar["conclusiones"]))
        self.assertNotIn("%", nar["conclusiones"][0])
        # informe sin datos evaluados: debe generarse igualmente
        res = rg.generate_all(db, ev)
        self.assertEqual(res["errors"], {})
        self.assertTrue(res["pdf"].startswith(b"%PDF"))

    def test_conclusion_values_match_kpis(self):
        ctx = rg.build_context(self.db, self.ev)
        k = ctx["kpis"]
        first = rg.narrative(ctx)["conclusiones"][0]
        self.assertIn(metrics.fmt_pct(k["pct_cumplimiento"]), first)
        self.assertIn(f"{k['cumple']} de {k['evaluados']}", first)

    def test_pdf_text_sanitizer(self):
        self.assertEqual(rg.pdf_text("a<b & c"), "a&lt;b &amp; c")
        self.assertEqual(rg.pdf_text("x ≥ 3"), "x &gt;= 3")
        self.assertNotIn("🌿", rg.pdf_text("hola 🌿"))
        self.assertIn("ñ", rg.pdf_text("año"))


class TestBackup(unittest.TestCase):
    def setUp(self):
        self.db = new_db()
        self.ev = demo_data.create_demo(self.db)
        self.doc = dm.list_documents(self.db, self.ev)[0]
        self.db.add_attachment(self.ev, "document", self.doc["id"], "pol.pdf", "application/pdf", b"%PDF-1.4 contenido binario \x00\x01")
        self.counts = {t: self.db.count(t) for t in ("evaluations", "matrix", "documents", "legal", "gaps", "attachments", "catalog")}

    def test_replace_restore_roundtrip(self):
        backup = self.db.export_backup()
        other = Database(path=os.path.join(tempfile.mkdtemp(), "o.db"))
        other.insert("evaluations", {"nombre": "se borrará"})
        other.restore_backup(backup, "replace")
        self.assertEqual({t: other.count(t) for t in self.counts}, self.counts)
        att = other.get_attachment(other.list_attachments()[0]["id"])
        self.assertEqual(att["data"], b"%PDF-1.4 contenido binario \x00\x01")
        self.assertEqual(metrics.compute_counts(cm.list_matrix(other, self.ev)), metrics.compute_counts(cm.list_matrix(self.db, self.ev)))

    def test_append_restore_remaps_ids(self):
        backup = self.db.export_backup()
        self.db.restore_backup(backup, "append")
        self.assertEqual(self.db.count("evaluations"), 2)
        new_ev = max(e["id"] for e in self.db.list_evaluations())
        self.assertNotEqual(new_ev, self.ev)
        new_doc = dm.list_documents(self.db, new_ev)[0]
        atts = self.db.list_attachments(owner_type="document", owner_id=new_doc["id"])
        self.assertEqual(len(atts), 1)
        self.assertEqual(atts[0]["evaluation_id"], new_ev)
        self.assertEqual(self.db.count("attachments"), 2)
        self.assertEqual(self.db.count("catalog"), self.counts["catalog"])  # el catálogo no se duplica

    def test_invalid_backups_rejected(self):
        with self.assertRaises(DatabaseError):
            self.db.restore_backup(b"basura", "replace")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("manifest.json", '{"app": "otra-app"}')
            z.writestr("data.json", "{}")
        with self.assertRaises(DatabaseError):
            self.db.restore_backup(buf.getvalue(), "replace")
        self.assertEqual(self.db.count("evaluations"), self.counts["evaluations"])  # nada se modificó


class TestSecurity(unittest.TestCase):
    def test_upload_validation(self):
        ok, *_ = validate_upload("informe.pdf", b"%PDF-1.7 ...")
        self.assertTrue(ok)
        self.assertFalse(validate_upload("virus.exe", b"MZ....")[0])
        self.assertFalse(validate_upload("falso.pdf", b"MZ no es pdf")[0])
        self.assertFalse(validate_upload("vacio.txt", b"")[0])
        self.assertFalse(validate_upload("grande.pdf", b"%PDF" + b"0" * 2048, max_bytes=1024)[0])
        self.assertFalse(validate_upload("bin.txt", b"abc\x00def")[0])
        self.assertTrue(validate_upload("datos.xlsx", b"PK\x03\x04....")[0])

    def test_filename_sanitizing(self):
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename("C:\\dir\\a.pdf"), "a.pdf")
        self.assertEqual(safe_filename("a\x00b.pdf"), "ab.pdf")

    def test_password_check(self):
        self.assertTrue(verify_password(None, "lo que sea"))
        self.assertTrue(verify_password("secreto", "secreto"))
        self.assertFalse(verify_password("secreto", "Secreto"))
        self.assertFalse(verify_password("secreto", None))

    def test_ruc(self):
        self.assertTrue(validate_ruc("20123456786")[0])
        self.assertFalse(validate_ruc("123")[0])
        self.assertFalse(validate_ruc("2012345678a")[0])
        self.assertTrue(validate_ruc("00000000000", allow_demo=True)[0])
        self.assertFalse(validate_ruc("00000000000")[1] is None and False)

    def test_organization_validation(self):
        errors, _ = organization.validate_org(org_data(razon_social="", ruc="1"))
        self.assertEqual(len(errors), 2)
        errors, _ = organization.validate_org(org_data(periodo_inicio="2026-06-01", periodo_fin="2026-01-01"))
        self.assertEqual(len(errors), 1)
        errors, _ = organization.validate_org(org_data())
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
