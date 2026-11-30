"""Prueba de humo de la interfaz usando un Streamlit SIMULADO (ver tests/stubs.py).

Ejecuta app.py y cada página, pulsando botones y enviando formularios, para detectar errores de código
(nombres, tipos, flujos). No valida el aspecto visual ni la compatibilidad con una versión concreta de Streamlit:
para eso ejecute la aplicación real (`streamlit run app.py`).

Ejecutar:  python -m unittest tests.ui_smoke_stub -v      (desde la carpeta del proyecto)
"""
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import stubs  # noqa: E402

FAKE = stubs.install()

from modules import compliance_matrix as cm  # noqa: E402
from modules import constants as C  # noqa: E402
from modules import database, demo_data, requirements_catalog as rc  # noqa: E402
from modules.database import Database  # noqa: E402


def run_app(fake, nav=None, press=(), overrides=None, uploads=None):
    fake.press, fake.overrides, fake.uploads = set(press), dict(overrides or {}), dict(uploads or {})
    fake.errors.clear()
    if nav:
        fake.session_state["nav"] = nav
    try:
        runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
    except (stubs.RerunException, stubs.StopException):
        pass


@unittest.skipIf(FAKE is None, "Streamlit real instalado: use streamlit run app.py para probar la interfaz")
class TestUISmoke(unittest.TestCase):
    def setUp(self):
        self.db = Database(path=os.path.join(tempfile.mkdtemp(), "ui.db"))
        database._DB = self.db
        FAKE.session_state.clear()
        FAKE.press, FAKE.overrides, FAKE.uploads = set(), {}, {}

    def tearDown(self):
        database._DB = None

    def vk(self, prefix, table, rid):
        """Clave de widget versionada vigente del registro (igual que en la interfaz)."""
        from modules import ui_common
        return ui_common.vkey(f"{prefix}{rid}" if prefix in ("oe",) else f"{prefix}_{rid}", self.db.get(table, rid))

    def test_every_page_renders_without_evaluations(self):
        import app  # noqa: F401  (para obtener PAGES)
        for label in app.PAGES:
            FAKE.session_state.clear()
            run_app(FAKE, nav=label)
            self.assertEqual(FAKE.errors, [], label)
        self.assertGreater(self.db.count("catalog"), 0)  # el catálogo se cargó solo

    def test_every_page_renders_with_demo_data(self):
        rc.ensure_seeded(self.db)
        demo_data.create_demo(self.db)
        import app
        for label in app.PAGES:
            run_app(FAKE, nav=label)
            self.assertEqual(FAKE.errors, [], label)

    def test_create_organization_and_matrix_loaded(self):
        ov = {"onew_nombre": "Evaluación UI", "onew_rs": "Empresa UI SAC", "onew_ruc": "20123456786", "onew_alc": "Alcance UI",
              "onew_evalr": "Auditor UI", "onew_fe": __import__("datetime").date(2026, 6, 1), "onew_norma": "ISO 14001:2015"}
        run_app(FAKE, nav="🏢 Datos de la organización", press=["➕ Crear evaluación"], overrides=ov)
        evs = self.db.list_evaluations()
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["norma"], "ISO 14001:2015")
        self.assertEqual(self.db.count("matrix", {"evaluation_id": evs[0]["id"]}), self.db.count("catalog", {"norma": "ISO 14001:2015"}))
        self.assertEqual(FAKE.session_state.get("_pending_eval_id") or FAKE.session_state.get("eval_id"), evs[0]["id"])

    def test_create_organization_rejects_invalid_data(self):
        ov = {"onew_nombre": "X", "onew_rs": "Empresa", "onew_ruc": "123", "onew_alc": "a", "onew_evalr": "b"}
        run_app(FAKE, nav="🏢 Datos de la organización", press=["➕ Crear evaluación"], overrides=ov)
        self.assertEqual(self.db.count("evaluations"), 0)
        self.assertTrue(any("RUC" in e for e in FAKE.errors))  # el error de validación se muestra al usuario

    def test_matrix_evaluation_saved_and_blocked(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        row = next(r for r in cm.list_matrix(self.db, ev) if not r["informativo"])
        k = self.vk("mxe", "matrix", row["id"])
        # NO CUMPLE con observación -> se guarda
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["💾 Guardar evaluación"],
                overrides={f"{k}_estado": C.NO_CUMPLE, f"{k}_obs": "Observación desde UI"})
        saved = self.db.get("matrix", row["id"])
        self.assertEqual(saved["estado"], C.NO_CUMPLE)
        self.assertEqual(saved["observaciones"], "Observación desde UI")
        # NO APLICA sin justificación -> bloqueado (la clave cambia porque el registro se actualizó)
        k = self.vk("mxe", "matrix", row["id"])
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["💾 Guardar evaluación"],
                overrides={f"{k}_estado": C.NO_APLICA, f"{k}_just": ""})
        self.assertEqual(self.db.get("matrix", row["id"])["estado"], C.NO_CUMPLE)
        self.assertTrue(any("justificación" in e for e in FAKE.errors))

    def test_attachment_upload_and_delete_record(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        row = next(r for r in cm.list_matrix(self.db, ev) if not r["informativo"])
        key = f"att_mx_{row['id']}"
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=[f"{key}_save"],
                uploads={f"{key}_up": stubs.make_uploaded("evidencia.pdf", b"%PDF-1.4 prueba")})
        self.assertEqual(len(self.db.list_attachments(owner_type="matrix", owner_id=row["id"])), 1)
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=[f"{key}_save"],
                uploads={f"{key}_up1": stubs.make_uploaded("malo.exe", b"MZ")})  # tras guardar, el cargador cambia de clave
        self.assertEqual(len(self.db.list_attachments(owner_type="matrix", owner_id=row["id"])), 1)  # rechazado
        self.assertTrue(any("no permitido" in e for e in FAKE.errors))

    def test_new_document_legal_and_gap_forms(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        n_docs, n_legal, n_gaps = (self.db.count(t, {"evaluation_id": ev}) for t in ("documents", "legal", "gaps"))
        run_app(FAKE, nav="🗂️ Gestión documentaria", press=["💾 Guardar documento"],
                overrides={"doc_0_cod": "UI-01", "doc_0_nom": "Documento UI", "doc_0_ver": "1"})
        run_app(FAKE, nav="⚖️ Matriz de requisitos legales", press=["💾 Guardar obligación"],
                overrides={"lg_0_n": "Norma UI", "lg_0_c": "UI-1"})
        run_app(FAKE, nav="🛠️ Brechas y plan de acción", press=["💾 Guardar brecha"],
                overrides={"gap_0_desc": "Brecha UI", "gap_0_cod": "BR-900"})
        self.assertEqual(self.db.count("documents", {"evaluation_id": ev}), n_docs + 1)
        self.assertEqual(self.db.count("legal", {"evaluation_id": ev}), n_legal + 1)
        self.assertEqual(self.db.count("gaps", {"evaluation_id": ev}), n_gaps + 1)
        # repetir con el mismo código no duplica
        run_app(FAKE, nav="🗂️ Gestión documentaria", press=["💾 Guardar documento"],
                overrides={"doc_0_cod": "UI-01", "doc_0_nom": "Otro"})
        self.assertEqual(self.db.count("documents", {"evaluation_id": ev}), n_docs + 1)

    def test_generate_gaps_button(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        self.db.execute("DELETE FROM gaps")
        run_app(FAKE, nav="🛠️ Brechas y plan de acción", press=["gap_gen"])
        self.assertGreater(self.db.count("gaps", {"evaluation_id": ev}), 0)

    def test_report_button_generates_downloadable_files(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        run_app(FAKE, nav="📄 Informes", press=["btn_generar_informe"])
        files = FAKE.session_state["report_files"][ev]
        self.assertEqual(files["errors"], {})
        self.assertTrue(files["pdf"].startswith(b"%PDF"))

    def test_backup_and_restore_buttons(self):
        rc.ensure_seeded(self.db)
        demo_data.create_demo(self.db)
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["bk_prepare"])
        backup = FAKE.session_state["backup_bytes"]
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["bk_restore"],
                uploads={"bk_up": stubs.make_uploaded("r.zip", backup)})
        self.assertEqual(self.db.count("evaluations"), 2)

    def test_password_gate(self):
        FAKE.secrets["APP_PASSWORD"] = "clave-123"
        try:
            run_app(FAKE, nav="🏢 Datos de la organización")
            self.assertFalse(FAKE.session_state.get("auth_ok"))
            run_app(FAKE, nav="🏢 Datos de la organización", overrides={})  # sin contraseña correcta
            self.assertFalse(FAKE.session_state.get("auth_ok"))
        finally:
            FAKE.secrets.pop("APP_PASSWORD")

    def test_peso_slider_persists(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        run_app(FAKE, nav="🏠 Inicio / Dashboard", overrides={f"peso_{ev}": 0.8})
        self.assertEqual(self.db.get_evaluation(ev)["peso_parcial"], 0.8)

    def test_edit_existing_items_and_secondary_flows(self):
        import io
        from modules import document_management as dm, legal_matrix as lm, action_plan as ap, excel_io
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        doc = dm.list_documents(self.db, ev)[0]
        leg = lm.list_legal(self.db, ev)[0]
        gap = ap.list_gaps(self.db, ev)[0]
        row = next(r for r in cm.list_matrix(self.db, ev) if not r["informativo"])
        # páginas con un elemento existente seleccionado (adjuntos, eliminación, vínculo de documento)
        for nav, ov in (("🗂️ Gestión documentaria", {"doc_sel": doc["id"]}), ("⚖️ Matriz de requisitos legales", {"lg_sel": leg["id"]}),
                        ("🛠️ Brechas y plan de acción", {"gap_sel": gap["id"]}),
                        ("✅ Matriz de cumplimiento documentario", {f"{self.vk('mxe', 'matrix', row['id'])}_link": doc["id"], "mx_e_pf": True})):
            for k, v in ov.items():
                if k.endswith("_sel"):
                    FAKE.session_state[k] = v
            run_app(FAKE, nav=nav, overrides=ov)
            self.assertEqual(FAKE.errors, [], nav)
        # vincular documento: completa los campos vacíos de la fila
        k = self.vk("mxe", "matrix", row["id"])
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["💾 Guardar evaluación"],
                overrides={f"{k}_link": doc["id"], f"{k}_estado": C.PARCIAL, f"{k}_obs": "obs"})
        saved = self.db.get("matrix", row["id"])
        self.assertTrue(saved["codigo_documental"])  # completado desde el documento vinculado
        # filtros de la matriz
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario",
                overrides={"mx_f_est": [C.NO_CUMPLE], "mx_f_pend": True, "mx_f_ord": "Estado", "mx_f_cap": [row["capitulo"]]})
        self.assertEqual(FAKE.errors, [])
        # importar matriz desde Excel por la interfaz
        data = excel_io.build_matrix_workbook(cm.list_matrix(self.db, ev))
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["mx_apply"],
                uploads={"mx_up": stubs.make_uploaded("m.xlsx", data)})
        self.assertEqual(FAKE.errors, [])
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", uploads={"mx_up": stubs.make_uploaded("m.xlsx", b"basura")})
        self.assertTrue(any("Excel" in e or "leer" in e for e in FAKE.errors))
        # importar catálogo y obligaciones legales
        run_app(FAKE, nav="📚 Catálogo de requisitos ISO", press=["cat_import_btn"],
                uploads={"cat_up": stubs.make_uploaded("c.xlsx", rc.CATALOG_FILE.read_bytes())})
        self.assertEqual(FAKE.errors, [])
        run_app(FAKE, nav="⚖️ Matriz de requisitos legales", press=["lg_apply"],
                uploads={"lg_up": stubs.make_uploaded("l.xlsx", lm.legal_to_workbook(lm.list_legal(self.db, ev)))})
        self.assertEqual(FAKE.errors, [])
        # eliminar con confirmación
        n = self.db.count("documents", {"evaluation_id": ev})
        FAKE.session_state["doc_sel"] = doc["id"]
        kd = self.vk("doc", "documents", doc["id"])
        run_app(FAKE, nav="🗂️ Gestión documentaria", press=[f"{kd}_del"], overrides={f"{kd}_delok": True})
        self.assertEqual(self.db.count("documents", {"evaluation_id": ev}), n - 1)

    def test_restore_replace_and_delete_evaluation(self):
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        backup = self.db.export_backup()
        self.db.insert("evaluations", {"nombre": "extra"})
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["bk_restore"],
                overrides={"bk_mode": "Reemplazar TODO el contenido actual por el de la copia", "bk_confirm": "REEMPLAZAR"},
                uploads={"bk_up": stubs.make_uploaded("r.zip", backup)})
        self.assertEqual(self.db.count("evaluations"), 1)
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["del_btn"],
                overrides={"del_ok": True, "del_sel": ev})
        self.assertEqual(self.db.count("evaluations"), 0)
        self.assertEqual(self.db.count("matrix"), 0)

    def test_edit_org_add_requirement_sync_delete_and_catalog_edit(self):
        from modules import action_plan as ap, legal_matrix as lm
        rc.ensure_seeded(self.db)
        ev = demo_data.create_demo(self.db)
        # editar datos de la organización activa
        ko = self.vk("oe", "evaluations", ev)
        run_app(FAKE, nav="🏢 Datos de la organización", press=["💾 Guardar cambios"],
                overrides={f"{ko}_nc": "Nombre comercial editado"})
        self.assertEqual(self.db.get_evaluation(ev)["nombre_comercial"], "Nombre comercial editado")
        self.assertEqual(FAKE.errors, [])
        run_app(FAKE, nav="🏢 Datos de la organización", press=["org_open_btn"])
        # agregar requisito adicional (y rechazar duplicado)
        n = self.db.count("matrix", {"evaluation_id": ev})
        # los widgets del formulario sin clave toman sus valores por defecto: se usa el simulado con etiqueta
        FAKE.overrides = {}
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["Agregar a la matriz"])
        self.assertEqual(self.db.count("matrix", {"evaluation_id": ev}), n)  # numeral vacío -> rechazado
        self.assertTrue(any("obligatorios" in e for e in FAKE.errors))
        # sincronizar y eliminar un registro de la matriz
        row = next(r for r in cm.list_matrix(self.db, ev) if not r["informativo"])
        km = self.vk("mxe", "matrix", row["id"])
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=[f"{km}_del"], overrides={f"{km}_delok": True})
        self.assertEqual(self.db.count("matrix", {"evaluation_id": ev}), n - 1)
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["mx_sync"])
        self.assertEqual(self.db.count("matrix", {"evaluation_id": ev}), n)
        # editar un requisito del catálogo
        cat = self.db.select("catalog", {"norma": "ISO 14001:2026"})[5]
        run_app(FAKE, nav="📚 Catálogo de requisitos ISO", press=["Guardar cambios del catálogo"],
                overrides={"cat_sel": cat["id"]})
        self.assertEqual(FAKE.errors, [])
        # borrar brecha y obligación legal
        gap, leg = ap.list_gaps(self.db, ev)[0], lm.list_legal(self.db, ev)[0]
        FAKE.session_state["gap_sel"], FAKE.session_state["lg_sel"] = gap["id"], leg["id"]
        kg, kl = self.vk("gap", "gaps", gap["id"]), self.vk("lg", "legal", leg["id"])
        run_app(FAKE, nav="🛠️ Brechas y plan de acción", press=[f"{kg}_del"], overrides={f"{kg}_delok": True})
        run_app(FAKE, nav="⚖️ Matriz de requisitos legales", press=[f"{kl}_del"], overrides={f"{kl}_delok": True})
        self.assertIsNone(self.db.get("gaps", gap["id"]))
        self.assertIsNone(self.db.get("legal", leg["id"]))

    def test_demo_create_and_delete_from_settings(self):
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["demo_create"], overrides={"demo_norma": "ISO 14001:2015"})
        evs = self.db.list_evaluations()
        self.assertEqual((len(evs), evs[0]["es_demo"], evs[0]["norma"]), (1, 1, "ISO 14001:2015"))
        run_app(FAKE, nav="⚙️ Configuración y copias de seguridad", press=["demo_del"], overrides={"demo_del_ok": True})
        self.assertEqual(self.db.count("evaluations"), 0)

    def test_dashboard_with_empty_matrix(self):
        ev = self.db.create_evaluation({"nombre": "vacía", "norma": "ISO 14001:2026", "razon_social": "X"})
        run_app(FAKE, nav="🏠 Inicio / Dashboard")
        self.assertEqual(FAKE.errors, [])
        run_app(FAKE, nav="📄 Informes", press=["btn_generar_informe"])
        self.assertTrue(FAKE.session_state["report_files"][ev]["pdf"].startswith(b"%PDF"))
        run_app(FAKE, nav="✅ Matriz de cumplimiento documentario", press=["mx_seed"])
        self.assertGreater(self.db.count("matrix", {"evaluation_id": ev}), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
