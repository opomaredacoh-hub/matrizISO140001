# Sistema de Gestión y Evaluación del Cumplimiento Documentario – ISO 14001

Aplicación web en **Python + Streamlit** para evaluar, registrar y analizar el cumplimiento documentario de los
requisitos de la norma **ISO 14001** (edición 2026 y 2015 para transición) y generar automáticamente un **informe técnico en
PDF, Word y Excel**.

## Qué hace

| Módulo | Contenido |
|---|---|
| Inicio / Dashboard | KPI, % de cumplimiento estricto y ponderado (peso configurable), gráficos, requisitos críticos, acciones pendientes |
| Datos de la organización | Los 15 datos solicitados, edición posterior, varias evaluaciones, consulta de evaluaciones anteriores |
| Catálogo de requisitos ISO | Requisitos por numeral con tipo de información documentada, evidencias y criterios; importable/exportable por Excel; estado de validación por requisito |
| Matriz de cumplimiento documentario | 20 columnas + justificación y verificaciones; filtros, orden, pendientes, adjuntos, importar/exportar Excel |
| Gestión documentaria | Registro de documentos con vigencia calculada y alertas (vencido, próximo a vencer, pendiente de aprobación, incompleto) |
| Matriz de requisitos legales | Registro propio del usuario (sin normas precargadas), evidencia, vigencia verificada, importar/exportar Excel |
| Brechas y plan de acción | Generación desde la matriz, seguimiento Pendiente → Cerrada, listado de acciones pendientes y vencidas |
| Informes | Botón **GENERAR INFORME DE CUMPLIMIENTO DOCUMENTARIO** (portada, índice, 21 apartados, anexos) en PDF, Word y Excel |
| Configuración y copias de seguridad | Respaldo y restauración (ZIP con adjuntos), datos de demostración, eliminación de evaluaciones |

### Reglas de evaluación (importante)

* `CUMPLE` **nunca** se asigna por la sola existencia de un documento. Exige evidencia (texto o archivo adjunto), verificación de la
  implementación y, si la norma exige información documentada, documento existente + vigencia + pertinencia verificadas.
* `NO APLICA` exige justificación escrita y se excluye del denominador.
* `PENDIENTE DE EVALUACIÓN` se muestra aparte y no cuenta como cumplido.
* **Cumplimiento estricto** = CUMPLE / (CUMPLE + PARCIAL + NO CUMPLE) × 100. **Avance ponderado** = (CUMPLE + peso × PARCIAL) / evaluados × 100.
* Los capítulos 1 a 3 (informativos) se muestran, pero no entran en los indicadores.

## Aviso sobre el catálogo normativo (léalo)

* El catálogo contiene **paráfrasis y resúmenes técnicos** con su numeral; no reproduce el texto de la norma.
* **No se tuvo acceso a una copia oficial de la norma.** Todas las filas se entregan como *«Pendiente de validación»*.
* ISO 14001:2026 (edición 4) fue publicada en abril de 2026 según ISO. La numeración de los subapartados nuevos (6.1.4 Riesgos y
  oportunidades, 6.1.5 Planificación de acciones, 6.3 Planificación de los cambios) y algunos detalles documentales provienen de
  **fuentes secundarias** y deben cotejarse con la norma oficial.
* Para validar: pestaña *Catálogo → Detalle y validación* (marque «Validado» fila por fila) o importe su catálogo oficial en Excel
  (*Catálogo → Importar / exportar*). El archivo base es `data/requirements_catalog.xlsx` y se regenera con `python scripts/build_catalog.py`.
* El módulo legal **no incluye normas** ni declara vigencia: usted registra sus obligaciones y su fuente.

## Estructura

```text
iso14001-compliance/
├── app.py                      # Punto de entrada (menú lateral, selección de evaluación, acceso)
├── requirements.txt
├── README.md
├── .gitignore
├── .streamlit/
│   ├── config.toml             # Tema verde, límites de carga
│   └── secrets.toml.example    # Plantilla de secretos (NO subir secrets.toml)
├── data/
│   └── requirements_catalog.xlsx   # Catálogo ISO 14001:2026 y 2015 (paráfrasis, pendiente de validación)
├── modules/
│   ├── constants.py            # Estados, colores, columnas
│   ├── database.py             # SQLite / PostgreSQL, CRUD, adjuntos, respaldo y restauración
│   ├── metrics.py              # Cálculos (puros, probados)
│   ├── excel_io.py             # Importación/exportación Excel (libro con fórmulas)
│   ├── security.py             # Validación de archivos, contraseña, RUC
│   ├── ui_common.py            # Estilos y utilidades de interfaz
│   ├── organization.py · requirements_catalog.py · compliance_matrix.py
│   ├── document_management.py · legal_matrix.py · action_plan.py
│   ├── dashboard.py · bundle.py · report_generator.py
│   ├── settings_backup.py · demo_data.py
├── scripts/build_catalog.py    # Regenera data/requirements_catalog.xlsx
├── tests/                      # 74 pruebas (ver docs/PRUEBAS.md)
└── docs/MANUAL_DE_USUARIO.md
```

## Ejecución local

Requisitos: Python 3.10 o superior.

```bash
git clone https://github.com/SU_USUARIO/iso14001-compliance.git
cd iso14001-compliance
python -m venv .venv
# Windows: .venv\Scripts\activate      |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Se abre en <http://localhost:8501>. La base SQLite se crea sola en `data/iso14001.db`. Para probar rápido: *Configuración y copias de
seguridad → Datos de demostración → Crear evaluación de demostración* (todo marcado como **[DEMO] – ficticio**).

### Pruebas

```bash
python -m unittest discover -s tests -v
```

(Si Streamlit/Plotly no están instalados, las pruebas usan sustitutos mínimos de `tests/stubs.py`. Con Streamlit instalado, la prueba de
humo de interfaz se omite: pruebe la interfaz ejecutando la app.)

## Publicar en GitHub (paso a paso)

1. Cree una cuenta en <https://github.com> si no tiene una.
2. Botón **New repository** → nombre `iso14001-compliance` → elija *Private* (recomendado, hay datos de su organización en la app, no en el repo) → **Create repository**.
3. Suba los archivos, con una de estas opciones:
   * **Desde el navegador:** en el repositorio, *Add file → Upload files*, arrastre **el contenido** de la carpeta (no la carpeta contenedora; `app.py` debe quedar en la raíz) y *Commit changes*. Los archivos ocultos (`.gitignore`, carpeta `.streamlit`) conviene subirlos con Git.
   * **Con Git (recomendado):**
     ```bash
     cd iso14001-compliance
     git init
     git add .
     git commit -m "Versión inicial"
     git branch -M main
     git remote add origin https://github.com/SU_USUARIO/iso14001-compliance.git
     git push -u origin main
     ```
4. Verifique que **no** se subieron `secrets.toml` ni archivos `.db` (el `.gitignore` los excluye).

## Publicar en Streamlit Community Cloud (paso a paso)

1. Entre a <https://share.streamlit.io> e inicie sesión con GitHub (autorice el acceso al repositorio, incluso si es privado).
2. **Create app** → *Deploy a public app from GitHub*.
3. **Repository:** `SU_USUARIO/iso14001-compliance` · **Branch:** `main` · **Main file path:** `app.py`.
4. **App URL:** elija un subdominio; la dirección será `https://SU-SUBDOMINIO.streamlit.app`.
5. *Advanced settings*: Python 3.12 (o 3.11) y pegue sus **Secrets** (ver abajo).
6. **Deploy**. La primera instalación tarda unos minutos.
7. Privacidad: por defecto la app es pública. Defina `APP_PASSWORD` y/o restrinja el acceso en *Settings → Sharing*.

### Secrets (Settings → Secrets)

```toml
APP_PASSWORD = "una-contraseña-larga"
DATABASE_URL = "postgresql://postgres.xxxx:CLAVE@aws-0-REGION.pooler.supabase.com:5432/postgres?sslmode=require"
```

## Persistencia de datos (muy importante)

El disco de Streamlit Community Cloud es **temporal**: una base SQLite se pierde al reiniciar o redesplegar. Tiene dos protecciones:

1. **PostgreSQL/Supabase (recomendado):** cree un proyecto gratuito en <https://supabase.com>, copie la cadena *Connection string → Session pooler*
   (compatible con IPv4), reemplace la clave (codifique caracteres especiales como `@` → `%40`) y guárdela como `DATABASE_URL` en *Secrets*. Las tablas se crean solas.
2. **Copias de seguridad:** *Configuración y copias de seguridad → Descargar copia (.zip)*. Incluye todo, adjuntos incluidos, y se restaura en la misma u otra instalación (SQLite o PostgreSQL).

## Seguridad básica incluida

* Contraseña de acceso opcional (`APP_PASSWORD`, comparación en tiempo constante). Sin ella, **cualquier visitante verá los mismos datos**: no hay usuarios ni roles.
* Credenciales solo en variables de entorno o *Secrets*; `.gitignore` excluye `secrets.toml` y las bases de datos.
* Consultas SQL parametrizadas y nombres de tabla/columna validados contra el esquema.
* Adjuntos: extensiones permitidas, tamaño máximo (5 MB por defecto), comprobación de la firma del archivo y nombre saneado.
* Los textos del usuario se escapan al generar PDF.

## Limitaciones conocidas

* Es una herramienta de evaluación **documentaria**; no sustituye una auditoría de certificación.
* Sin autenticación por usuario ni control de cambios por autor. Una sola base compartida por instalación.
* La ruta PostgreSQL se programó pero **no se pudo probar contra un servidor real** en el entorno de desarrollo; pruébela con un proyecto Supabase vacío antes de usarla con datos reales.
* La interfaz se verificó con un Streamlit simulado (flujos y errores de código), no con el Streamlit real. Revise el aspecto y el comportamiento en su entorno.
* El texto muy extenso de una celda se abrevia en las tablas del informe (el Excel conserva el texto completo).
* Los gráficos del PDF/Word se generan con Matplotlib; los del tablero con Plotly.

## Solución de problemas

| Síntoma | Causa / solución |
|---|---|
| «No se pudo abrir la base de datos» | Revise `DATABASE_URL` (clave codificada, `sslmode=require`, cadena *pooler*) o permisos de escritura en `data/`. |
| Los datos desaparecieron en Streamlit Cloud | Usaba SQLite. Configure `DATABASE_URL` y restaure su último respaldo. |
| Error al instalar `psycopg2-binary` | Quite esa línea de `requirements.txt` si no usará PostgreSQL. |
| El catálogo aparece vacío | Verifique que `data/requirements_catalog.xlsx` esté en el repositorio o impórtelo desde la página del catálogo. |
