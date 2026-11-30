# Pruebas de funcionamiento

Resultado de la última ejecución: **74 de 74 pruebas correctas** (`python -m unittest discover -s tests -p "*.py" -v`).

Entorno de ejecución: Python 3.12.3, pandas 3.0.6, openpyxl 3.1.5, reportlab 5.0.1, python-docx 1.2.0, matplotlib 3.11.2, LibreOffice (recálculo de fórmulas) y poppler (lectura del PDF).

## Resumen por área

| Área (clase de prueba) | N.º de pruebas | Qué demuestra |
|---|---|---|
| TestActionPlan | 3 | Generación de brechas sin duplicar, no se inventan causas, vencidas primero, cierre exige evidencia |
| TestBackup | 3 | Restauración total y como evaluaciones nuevas (ids y adjuntos remapeados), respaldos inválidos rechazados sin modificar datos |
| TestCatalog | 5 | Carga del catálogo (2026 = 2015 + 2 requisitos), unicidad, tipos de información, idempotencia, importación inválida |
| TestDatabase | 4 | CRUD, duplicados, nombres inválidos, inyección SQL en valores, borrado en cascada |
| TestDocumentsAndLegal | 3 | Validación de documentos y obligaciones legales, duplicados |
| TestExcel | 6 | Exportar → editar → importar, rechazo de filas inválidas, libro completo con fórmulas recalculadas = indicadores del sistema |
| TestMatrixRules | 10 | NO APLICA exige justificación; CUMPLE no se otorga por un documento; filtros y orden; duplicados; sincronización |
| TestMetrics | 11 | Escenario controlado de cálculo, exclusión de NO APLICA y pendientes, peso ponderado, división por cero, vigencia de documentos, brechas vencidas, orden natural |
| TestReports | 7 | PDF (páginas, numeración, 21 apartados, cifras), Word (estructura), conclusiones solo con datos reales, evaluación vacía |
| TestSecurity | 5 | Adjuntos (extensión, tamaño, firma), nombres de archivo, contraseña, RUC, validación de organización |
| TestUISmoke | 17 | Ejecuta app.py y las 9 páginas con Streamlit simulado, formularios, adjuntos, importaciones, informes, respaldos, acceso |

## Caso de prueba de cálculo (escenario controlado)

10 requisitos evaluables + 2 capítulos informativos: 4 CUMPLE, 2 PARCIAL, 2 NO CUMPLE, 1 NO APLICA, 1 PENDIENTE.

| Indicador | Esperado | Resultado del sistema |
|---|---|---|
| Registrados / aplicables | 10 / 9 | 10 / 9 |
| Evaluados | 8 | 8 |
| Cumplimiento estricto | 4/8 = 50,0 % | 50,0 % |
| Parcial | 2/8 = 25,0 % | 25,0 % |
| Incumplimiento | 2/8 = 25,0 % | 25,0 % |
| Avance ponderado (peso 0,5) | (4+0,5×2)/8 = 62,5 % | 62,5 % |
| Avance de la evaluación | 8/9 = 88,9 % | 88,9 % |
| Sin evaluados | N/D (sin error) | N/D |

Con los datos de demostración (34 requisitos evaluables): 19 CUMPLE, 5 PARCIAL, 5 NO CUMPLE, 2 NO APLICA, 3 PENDIENTE → 19/29 = 65,5 % estricto; (19+0,5×5)/29 = 74,1 % ponderado. El libro Excel exportado, recalculado con LibreOffice (62 fórmulas, 0 errores), da exactamente los mismos valores.

## Otras comprobaciones realizadas

* PDF de 14 páginas (A4 vertical + hojas horizontales para la matriz), portada, índice con páginas, encabezado/pie con «Página X de Y», tablas con colores de estado y 4 gráficos; revisado visualmente.
* Word equivalente (14 páginas tras convertirlo con LibreOffice), con secciones horizontal/vertical y numeración de página.
* Informe de una evaluación sin ningún requisito evaluado: se genera y declara que no es posible concluir.

## Lo que NO se pudo verificar en el entorno de desarrollo

* **Streamlit real y Plotly:** no estaban instalados y no había red. La interfaz se probó con un simulador (`tests/stubs.py`) que detecta errores de código y de flujo, pero **no** el aspecto visual ni cambios de API entre versiones de Streamlit (el código usa `width="stretch"` con reserva a `use_container_width`). Los gráficos Plotly del tablero no se renderizaron.
* **PostgreSQL / Supabase:** el código está escrito pero no se ejecutó contra un servidor real.
* **Despliegue en Streamlit Community Cloud:** no se realizó.
* **Catálogo normativo:** no se cotejó con una copia oficial (todas las filas figuran «Pendiente de validación»).

## Detalle de pruebas

**TestActionPlan**
* `test_closing_requires_evidence_and_efficacy` — OK
* `test_generation_without_duplicates` — OK
* `test_pending_and_overdue_listing` — OK

**TestBackup**
* `test_append_restore_remaps_ids` — OK
* `test_invalid_backups_rejected` — OK
* `test_replace_restore_roundtrip` — OK

**TestCatalog**
* `test_all_rows_pending_validation_and_unique` — OK
* `test_documented_information_types` — OK
* `test_import_rejects_invalid_type` — OK
* `test_reseed_is_idempotent` — OK
* `test_seed_and_structure` — OK

**TestDatabase**
* `test_crud_and_duplicates` — OK
* `test_delete_evaluation_cascades` — OK
* `test_invalid_names_are_rejected` — OK
* `test_sql_injection_in_values_is_harmless` — OK

**TestDocumentsAndLegal**
* `test_document_saved_and_enriched` — OK
* `test_document_validation` — OK
* `test_legal_rules` — OK

**TestExcel**
* `test_bad_inputs` — OK
* `test_full_workbook_formulas_match_python_indicators` — OK
* `test_legal_import` — OK
* `test_reimport_of_unmodified_export_changes_nothing` — OK
* `test_roundtrip_applies_valid_and_rejects_invalid_rows` — OK
* `test_unknown_rows_only_added_when_requested` — OK

**TestMatrixRules**
* `test_cumple_not_granted_by_document_alone` — OK
* `test_cumple_on_documentary_requirement_needs_document` — OK
* `test_cumple_with_attachment_as_evidence` — OK
* `test_custom_row_duplicates` — OK
* `test_delete_with_attachments_and_resync` — OK
* `test_filters_and_sort` — OK
* `test_informative_chapters_excluded_from_indicators` — OK
* `test_invalid_state_and_date_rejected` — OK
* `test_matrix_loaded_from_catalog_without_duplicates` — OK
* `test_na_requires_justification` — OK

**TestMetrics**
* `test_aplicabilidad_no_aplica_wins` — OK
* `test_chapters_and_ranking` — OK
* `test_counts` — OK
* `test_critical_requirements` — OK
* `test_document_states` — OK
* `test_gap_overdue_and_codes` — OK
* `test_missing_documents` — OK
* `test_natural_numeral_order` — OK
* `test_no_evaluated_requirements_gives_none_not_error` — OK
* `test_percentages_exclude_na_and_pending` — OK
* `test_weight_is_configurable_and_clamped` — OK

**TestReports**
* `test_all_formats_generated` — OK
* `test_conclusion_values_match_kpis` — OK
* `test_conclusions_use_only_real_results` — OK
* `test_docx_structure` — OK
* `test_pdf_has_pages_numbers_and_all_sections` — OK
* `test_pdf_numbers_match_indicators` — OK
* `test_pdf_text_sanitizer` — OK

**TestSecurity**
* `test_filename_sanitizing` — OK
* `test_organization_validation` — OK
* `test_password_check` — OK
* `test_ruc` — OK
* `test_upload_validation` — OK

**TestUISmoke**
* `test_attachment_upload_and_delete_record` — OK
* `test_backup_and_restore_buttons` — OK
* `test_create_organization_and_matrix_loaded` — OK
* `test_create_organization_rejects_invalid_data` — OK
* `test_dashboard_with_empty_matrix` — OK
* `test_demo_create_and_delete_from_settings` — OK
* `test_edit_existing_items_and_secondary_flows` — OK
* `test_edit_org_add_requirement_sync_delete_and_catalog_edit` — OK
* `test_every_page_renders_with_demo_data` — OK
* `test_every_page_renders_without_evaluations` — OK
* `test_generate_gaps_button` — OK
* `test_matrix_evaluation_saved_and_blocked` — OK
* `test_new_document_legal_and_gap_forms` — OK
* `test_password_gate` — OK
* `test_peso_slider_persists` — OK
* `test_report_button_generates_downloadable_files` — OK
* `test_restore_replace_and_delete_evaluation` — OK
