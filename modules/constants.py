"""Constantes compartidas por todos los módulos del sistema."""
from __future__ import annotations

APP_NAME = "SISTEMA DE GESTIÓN Y EVALUACIÓN DEL CUMPLIMIENTO DOCUMENTARIO – ISO 14001"
APP_SHORT = "Cumplimiento Documentario ISO 14001"
APP_VERSION = "1.0.0"

NORMAS = ["ISO 14001:2026", "ISO 14001:2015"]
DEFAULT_NORMA = "ISO 14001:2026"

# --------------------------------------------------------------------------
# Estados de cumplimiento
# --------------------------------------------------------------------------
CUMPLE = "CUMPLE"
PARCIAL = "CUMPLE PARCIALMENTE"
NO_CUMPLE = "NO CUMPLE"
NO_APLICA = "NO APLICA"
PENDIENTE = "PENDIENTE DE EVALUACIÓN"
ESTADOS = [CUMPLE, PARCIAL, NO_CUMPLE, NO_APLICA, PENDIENTE]

ESTADO_DEFINICION = {
    CUMPLE: "El requisito está implementado y existe evidencia suficiente, vigente y pertinente.",
    PARCIAL: "Existe implementación, pero presenta deficiencias (documentales u operativas).",
    NO_CUMPLE: "El requisito no está implementado o no existe evidencia suficiente.",
    NO_APLICA: "El requisito no corresponde al alcance de la organización (justificación obligatoria).",
    PENDIENTE: "Todavía no se ha revisado el requisito.",
}

APLICA_SI = "Aplica"
APLICA_NO = "No aplica"

# Paleta corporativa
COLOR_VERDE_OSCURO = "#14532D"
COLOR_VERDE = "#2E7D32"
COLOR_VERDE_CLARO = "#E8F5E9"
COLOR_GRIS_CLARO = "#F3F4F6"
COLOR_AZUL_OSCURO = "#0D3B66"
COLOR_BLANCO = "#FFFFFF"

# Semáforo de estados (fondo, texto)
ESTADO_COLOR = {
    CUMPLE: "#2E9E4F",
    PARCIAL: "#F2C94C",
    NO_CUMPLE: "#D64545",
    NO_APLICA: "#9AA0A6",
    PENDIENTE: "#2F80ED",
}
ESTADO_TEXT_COLOR = {
    CUMPLE: "#FFFFFF",
    PARCIAL: "#3D3100",
    NO_CUMPLE: "#FFFFFF",
    NO_APLICA: "#FFFFFF",
    PENDIENTE: "#FFFFFF",
}
ESTADO_EMOJI = {CUMPLE: "🟢", PARCIAL: "🟡", NO_CUMPLE: "🔴", NO_APLICA: "⚪", PENDIENTE: "🔵"}

# --------------------------------------------------------------------------
# Tipos de información documentada (catálogo / matriz)
# --------------------------------------------------------------------------
T_INFORMATIVO = "Informativo"
T_MANTENER = "Obligatoria – mantener"
T_CONSERVAR = "Obligatoria – conservar"
T_EVIDENCIA = "Evidencia recomendada"
T_SIN_DOC = "Sin documento específico"
TIPOS_INFO = [T_MANTENER, T_CONSERVAR, T_EVIDENCIA, T_SIN_DOC, T_INFORMATIVO]

TIPO_INFO_AYUDA = {
    T_MANTENER: "La norma exige mantener información documentada (documento vigente y controlado).",
    T_CONSERVAR: "La norma exige conservar información documentada como evidencia (registros).",
    T_EVIDENCIA: "La norma no exige un documento, pero se recomienda una evidencia operativa.",
    T_SIN_DOC: "El requisito no exige un documento específico; se demuestra con la implementación.",
    T_INFORMATIVO: "Capítulo informativo: no contiene requisitos auditables y no entra en los indicadores.",
}

CAPITULOS = {
    "1": "1. Objeto y campo de aplicación",
    "2": "2. Referencias normativas",
    "3": "3. Términos y definiciones",
    "4": "4. Contexto de la organización",
    "5": "5. Liderazgo",
    "6": "6. Planificación",
    "7": "7. Apoyo",
    "8": "8. Operación",
    "9": "9. Evaluación del desempeño",
    "10": "10. Mejora",
}

# --------------------------------------------------------------------------
# Documentos
# --------------------------------------------------------------------------
TIPOS_DOCUMENTO = [
    "Política ambiental", "Manual", "Procedimiento", "Instructivo", "Plan",
    "Programa ambiental", "Matriz", "Registro", "Informe", "Acta", "Formato", "Otro",
]
VIG_VIGENTE = "Vigente"
VIG_PROXIMO = "Próximo a vencer"
VIG_VENCIDO = "Vencido"
VIG_PEND_APROB = "Pendiente de aprobación"
VIG_OBSOLETO = "Obsoleto"
ESTADOS_VIGENCIA = [VIG_VIGENTE, VIG_PROXIMO, VIG_VENCIDO, VIG_PEND_APROB, VIG_OBSOLETO]
VIG_COLOR = {
    VIG_VIGENTE: "#2E9E4F", VIG_PROXIMO: "#F2C94C", VIG_VENCIDO: "#D64545",
    VIG_PEND_APROB: "#2F80ED", VIG_OBSOLETO: "#9AA0A6",
}
DIAS_ALERTA_VENCIMIENTO = 30

# --------------------------------------------------------------------------
# Brechas / plan de acción
# --------------------------------------------------------------------------
G_PENDIENTE = "Pendiente"
G_PROCESO = "En proceso"
G_IMPLEMENTADA = "Implementada"
G_VERIFICADA = "Verificada"
G_CERRADA = "Cerrada"
ESTADOS_BRECHA = [G_PENDIENTE, G_PROCESO, G_IMPLEMENTADA, G_VERIFICADA, G_CERRADA]
ESTADOS_BRECHA_ABIERTOS = [G_PENDIENTE, G_PROCESO, G_IMPLEMENTADA]
PRIORIDADES = ["Alta", "Media", "Baja"]

# --------------------------------------------------------------------------
# Matriz: campos <-> encabezados (orden de la especificación)
# --------------------------------------------------------------------------
MATRIX_COLUMNS = [
    ("n", "N.º"),
    ("numeral", "Numeral ISO"),
    ("requisito", "Requisito"),
    ("descripcion", "Descripción"),
    ("tipo_info", "Tipo de información"),
    ("documento_requerido", "Documento requerido"),
    ("codigo_documental", "Código documental"),
    ("documento_existente", "Documento existente"),
    ("version_doc", "Versión"),
    ("fecha_aprobacion", "Fecha de aprobación"),
    ("responsable", "Responsable"),
    ("ubicacion", "Ubicación"),
    ("evidencia", "Evidencia"),
    ("aplicabilidad", "Aplicabilidad"),
    ("estado", "Estado"),
    ("observaciones", "Observaciones"),
    ("brecha", "Brecha identificada"),
    ("accion_requerida", "Acción requerida"),
    ("responsable_accion", "Responsable de acción"),
    ("fecha_limite", "Fecha límite"),
]
# Columnas adicionales (necesarias para reimportar sin perder información)
MATRIX_EXTRA_COLUMNS = [
    ("capitulo", "Capítulo"),
    ("justificacion_na", "Justificación (No aplica)"),
    ("verif_vigencia", "Verif. vigencia"),
    ("verif_pertinencia", "Verif. pertinencia"),
    ("verif_implementacion", "Verif. implementación"),
    ("informativo", "Informativo"),
]
MATRIX_HEADERS = dict(MATRIX_COLUMNS + MATRIX_EXTRA_COLUMNS)

# Campos que el evaluador puede modificar en una fila de la matriz
MATRIX_EDITABLE = [
    "codigo_documental", "documento_existente", "version_doc", "fecha_aprobacion",
    "responsable", "ubicacion", "evidencia", "estado", "justificacion_na",
    "observaciones", "brecha", "accion_requerida", "responsable_accion",
    "fecha_limite", "verif_vigencia", "verif_pertinencia", "verif_implementacion",
]

# --------------------------------------------------------------------------
# Archivos adjuntos
# --------------------------------------------------------------------------
MAX_UPLOAD_MB = 5
ALLOWED_EXTENSIONS = {
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "png", "jpg", "jpeg", "txt", "csv",
}

NOTA_LEGAL_CATALOGO = (
    "Los requisitos del catálogo son resúmenes técnicos y paráfrasis con referencia al numeral; "
    "no reproducen el texto protegido de la norma ni lo sustituyen. Todo el catálogo se entrega "
    "marcado como 'Pendiente de validación' hasta que el usuario lo coteje con una copia legítima "
    "de la norma."
)
