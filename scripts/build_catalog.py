"""Genera data/requirements_catalog.xlsx.

El catálogo contiene PARÁFRASIS y resúmenes técnicos (no texto literal de la norma).
Todas las filas se entregan con estado "Pendiente de validación": el usuario debe cotejarlas
con una copia legítima de la norma y puede importar su propio catálogo desde Excel
(pestaña "Catálogo de requisitos ISO" de la aplicación).

Uso:  python scripts/build_catalog.py
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "requirements_catalog.xlsx"

INF = "Informativo"
MANT = "Obligatoria – mantener"
CONS = "Obligatoria – conservar"
EVID = "Evidencia recomendada"
SIN = "Sin documento específico"

CAPITULOS = {
    "1": "1. Objeto y campo de aplicación", "2": "2. Referencias normativas",
    "3": "3. Términos y definiciones", "4": "4. Contexto de la organización",
    "5": "5. Liderazgo", "6": "6. Planificación", "7": "7. Apoyo", "8": "8. Operación",
    "9": "9. Evaluación del desempeño", "10": "10. Mejora",
}

FUENTE_2015 = ("Estructura publicada de ISO 14001:2015; paráfrasis del autor del catálogo. "
               "Cotejar con copia legítima de la norma.")
FUENTE_2026 = ("Estructura base de ISO 14001:2015 + cambios reportados por ISO y DNV (abril 2026); "
               "numeración de subapartados reportada por fuentes secundarias. "
               "Cotejar obligatoriamente con copia legítima de ISO 14001:2026.")


def R(num, req, desc, interp, tipo, infodoc, evid, crit, docs, obs, aplic="Toda organización"):
    return dict(numeral=num, requisito=req, descripcion=desc, interpretacion=interp, tipo_info=tipo,
                info_documentada=infodoc, evidencias=evid, criterios=crit, documentos=docs,
                obs_auditor=obs, aplicabilidad=aplic)


ROWS_2015 = [
    R("1", "Objeto y campo de aplicación",
      "Indica la finalidad de la norma: fijar requisitos de un sistema de gestión ambiental (SGA) que la "
      "organización puede usar para mejorar su desempeño ambiental, cumplir sus obligaciones y lograr los "
      "resultados previstos. Es aplicable a organizaciones de cualquier tamaño, tipo y naturaleza.",
      "Capítulo informativo. Sirve de marco para definir el alcance del SGA; no se audita por separado.",
      INF, "No genera requisitos documentarios.", "No aplica.", "No se evalúa; no entra en los indicadores.",
      "Ninguno.", "Verificar que el alcance del SGA (numeral 4.3) sea coherente con este campo de aplicación.",
      "No evaluable"),
    R("2", "Referencias normativas",
      "Capítulo de referencias normativas. En la edición 2015 la norma declara que no contiene referencias "
      "normativas obligatorias.",
      "Capítulo informativo; confirmar en la copia oficial de la edición evaluada.",
      INF, "No genera requisitos documentarios.", "No aplica.", "No se evalúa; no entra en los indicadores.",
      "Ninguno.", "Confirmar contenido en la copia oficial de la edición seleccionada.", "No evaluable"),
    R("3", "Términos y definiciones",
      "Remite a las definiciones de los términos usados por la norma (organización, parte interesada, aspecto "
      "ambiental, impacto ambiental, información documentada, desempeño ambiental, etc.).",
      "Capítulo informativo. Úselo para unificar el lenguaje técnico del SGA.",
      INF, "No genera requisitos documentarios.", "No aplica.", "No se evalúa; no entra en los indicadores.",
      "Ninguno.", "Comprobar que la organización use los términos de forma coherente con la norma.",
      "No evaluable"),
    R("4.1", "Comprensión de la organización y de su contexto",
      "La organización determina las cuestiones externas e internas pertinentes a su propósito que afectan "
      "su capacidad de lograr los resultados previstos del SGA, incluidas las condiciones ambientales que "
      "puedan afectarla o ser afectadas por ella.",
      "Análisis de contexto con enfoque ambiental (p. ej. FODA, PESTEL), actualizado cuando cambian las circunstancias.",
      SIN, "La norma no exige documentar este análisis; se recomienda conservarlo como evidencia.",
      "Análisis de contexto; actas de revisión por la dirección; planificación estratégica.",
      "Se identifican cuestiones internas y externas ambientales, se revisan periódicamente y alimentan la planificación (6.1).",
      "Análisis de contexto de la organización (recomendado).",
      "No exigir un procedimiento; verificar que el análisis exista, esté vigente y se use en la planificación."),
    R("4.2", "Comprensión de las necesidades y expectativas de las partes interesadas",
      "La organización determina las partes interesadas pertinentes al SGA, sus necesidades y expectativas "
      "pertinentes, y cuáles de ellas se convierten en requisitos legales y otros requisitos.",
      "Identificar partes interesadas (autoridades, comunidad, clientes, trabajadores, proveedores, etc.) y "
      "decidir qué expectativas la organización asume como obligaciones.",
      EVID, "No se exige un documento específico; la matriz de partes interesadas es práctica habitual.",
      "Matriz de partes interesadas; registro de requisitos asumidos voluntariamente.",
      "Hay partes interesadas identificadas, necesidades y expectativas pertinentes y vínculo con los requisitos legales y otros (6.1.3).",
      "Matriz de partes interesadas (recomendada).",
      "Verificar la trazabilidad entre expectativas asumidas y la matriz de requisitos legales y otros."),
    R("4.3", "Determinación del alcance del sistema de gestión ambiental",
      "La organización determina los límites y la aplicabilidad del SGA considerando el contexto, los "
      "requisitos legales y otros, sus unidades, funciones y límites físicos, sus actividades, productos y "
      "servicios, y su autoridad y capacidad de ejercer control e influencia. El alcance debe estar disponible "
      "como información documentada.",
      "Declaración formal del alcance (qué sedes, procesos, productos y servicios cubre el SGA y por qué).",
      MANT, "Se debe mantener el alcance como información documentada y ponerlo a disposición de las partes interesadas.",
      "Documento de alcance; manual del SGA; página web o medio de difusión del alcance.",
      "El alcance está documentado, aprobado, vigente y es coherente con el contexto y los procesos reales.",
      "Declaración o documento del alcance del SGA.",
      "Contrastar el alcance escrito con los procesos y sedes visitados; excluir actividades no justificadas."),
    R("4.4", "Sistema de gestión ambiental",
      "La organización establece, implementa, mantiene y mejora continuamente un SGA, incluidos los procesos "
      "necesarios y sus interacciones, conforme a los requisitos de la norma.",
      "Es el requisito integrador: el sistema debe existir, operar y mejorar. No exige un manual específico.",
      SIN, "No exige un documento específico.",
      "Mapa de procesos; manual o descripción del SGA (opcional); documentos del sistema; resultados de auditorías.",
      "Los procesos del SGA están definidos, interactúan y se mantienen; hay evidencia de mejora.",
      "Mapa de procesos o descripción del SGA (recomendado).",
      "Evaluar el sistema en conjunto, no solo cada numeral de forma aislada."),
    R("5.1", "Liderazgo y compromiso",
      "La alta dirección demuestra liderazgo y compromiso: asume responsabilidad por la eficacia del SGA, "
      "asegura que la política y los objetivos sean compatibles con la dirección estratégica, integra el SGA "
      "en los procesos de negocio, proporciona recursos, comunica la importancia de la gestión ambiental, "
      "dirige y apoya a las personas y promueve la mejora continua.",
      "Se demuestra con decisiones y conductas de la dirección, no con un documento.",
      SIN, "No exige un documento específico.",
      "Actas de comité; revisión por la dirección; asignación de presupuesto; comunicados; entrevistas a la alta dirección.",
      "La alta dirección participa activamente y existe evidencia de recursos, comunicación y apoyo al SGA.",
      "Evidencias de participación de la dirección (actas, comunicados).",
      "Entrevistar a la alta dirección; no aceptar solo la firma de la política como evidencia de liderazgo."),
    R("5.2", "Política ambiental",
      "La alta dirección establece, implementa y mantiene una política ambiental apropiada al propósito y "
      "contexto de la organización, que incluya compromisos de protección del ambiente (incluida la "
      "prevención de la contaminación), de cumplimiento de requisitos legales y otros, y de mejora continua "
      "del SGA, y que sirva de marco para los objetivos. Debe estar documentada, comunicada internamente y "
      "disponible para las partes interesadas.",
      "Política firmada por la alta dirección, vigente, difundida y accesible al público interesado.",
      MANT, "Se debe mantener la política como información documentada, comunicarla y ponerla a disposición.",
      "Política ambiental firmada; registros de difusión; publicación visible; entrevistas al personal.",
      "Contiene los compromisos exigidos, es apropiada a la organización, está aprobada, vigente y comunicada.",
      "Política ambiental.",
      "Verificar fecha de aprobación, firma vigente y que el personal conozca el contenido."),
    R("5.3", "Roles, responsabilidades y autoridades en la organización",
      "La alta dirección asigna y comunica las responsabilidades y autoridades pertinentes, incluyendo "
      "asegurar la conformidad del SGA y reportar su desempeño a la alta dirección.",
      "Roles del SGA definidos y comunicados (representante de la dirección, responsables de procesos, etc.).",
      EVID, "No se exige un documento específico; es habitual evidenciarlo con organigrama o perfiles.",
      "Organigrama; manual de organización y funciones; designación formal del responsable del SGA; perfiles de puesto.",
      "Los roles están definidos, comunicados y entendidos; existe un responsable de reportar el desempeño del SGA.",
      "Designación del responsable del SGA y descripción de funciones ambientales (recomendado).",
      "Preguntar al personal clave quién es responsable de qué en materia ambiental."),
    R("6.1.1", "Acciones para abordar riesgos y oportunidades – Generalidades",
      "La organización planifica el SGA considerando las cuestiones del contexto y las necesidades de las "
      "partes interesadas, y determina los riesgos y oportunidades relacionados con sus aspectos ambientales, "
      "sus requisitos legales y otros, y otras cuestiones del SGA, incluyendo posibles situaciones de "
      "emergencia. Mantiene información documentada sobre esos riesgos y oportunidades y sobre los procesos "
      "necesarios, en la medida en que genere confianza en que se ejecutan según lo planificado.",
      "Matriz o registro de riesgos y oportunidades ambientales vinculado al contexto, aspectos y obligaciones.",
      MANT, "Se debe mantener información documentada de los riesgos y oportunidades y de los procesos necesarios (en la medida necesaria).",
      "Matriz de riesgos y oportunidades; procedimiento o descripción del proceso de planificación.",
      "Existen riesgos y oportunidades identificados, vinculados al contexto y con acciones; el registro está vigente.",
      "Matriz de riesgos y oportunidades ambientales.",
      "Comprobar trazabilidad con 4.1, 4.2, 6.1.2 y 6.1.3 y que se hayan considerado emergencias potenciales."),
    R("6.1.2", "Aspectos ambientales",
      "La organización determina los aspectos ambientales de sus actividades, productos y servicios que puede "
      "controlar o influir, y sus impactos asociados, con una perspectiva de ciclo de vida; considera cambios, "
      "condiciones anormales y emergencias razonablemente previsibles; define criterios para determinar los "
      "aspectos significativos y los comunica. Mantiene información documentada de aspectos e impactos, de los "
      "criterios y de los aspectos significativos.",
      "Matriz de identificación y evaluación de aspectos e impactos ambientales con criterios de significancia explícitos.",
      MANT, "Se debe mantener información documentada de: aspectos e impactos, criterios de significancia y aspectos significativos.",
      "Matriz de aspectos e impactos; metodología de evaluación; listado de aspectos significativos; registros de revisión.",
      "Cubre todas las actividades y condiciones (normal, anormal, emergencia), usa criterios definidos y está actualizada.",
      "Matriz de aspectos e impactos ambientales y su metodología.",
      "Verificar cobertura de todas las áreas visitadas y actualización tras cambios en procesos."),
    R("6.1.3", "Requisitos legales y otros requisitos",
      "La organización determina y tiene acceso a los requisitos legales y otros requisitos aplicables a sus "
      "aspectos ambientales, determina cómo se aplican a la organización y los tiene en cuenta en el SGA. "
      "Mantiene información documentada sobre ellos.",
      "Matriz de requisitos legales y otros, con fuentes verificables y actualizada periódicamente.",
      MANT, "Se debe mantener información documentada de los requisitos legales y otros requisitos.",
      "Matriz legal; suscripciones o fuentes de actualización normativa; registros de actualización.",
      "Los requisitos aplicables están identificados, referenciados a su fuente oficial, actualizados y vinculados a aspectos.",
      "Matriz de requisitos legales y otros requisitos.",
      "Verificar vigencia de las normas listadas en fuentes oficiales; no asumir vigencia sin comprobarla."),
    R("6.1.4", "Planificación de acciones",
      "La organización planifica acciones para abordar sus aspectos ambientales significativos, sus requisitos "
      "legales y otros y los riesgos y oportunidades; define cómo integrar e implementar esas acciones en los "
      "procesos del SGA y cómo evaluar su eficacia, considerando opciones tecnológicas, financieras, "
      "operacionales y comerciales.",
      "Plan o programa de acciones derivado de los aspectos significativos, obligaciones y riesgos/oportunidades.",
      EVID, "No se exige un documento específico; el programa o plan de acción es la evidencia habitual.",
      "Programa de gestión ambiental; plan de acción; presupuestos; seguimiento.",
      "Cada aspecto significativo, obligación y riesgo relevante tiene acciones asignadas y seguimiento.",
      "Plan o programa de acciones ambientales (recomendado).",
      "Seleccionar un aspecto significativo y seguir la trazabilidad hasta su acción y resultado."),
    R("6.2.1", "Objetivos ambientales",
      "La organización establece objetivos ambientales en las funciones y niveles pertinentes, coherentes con "
      "la política, medibles cuando sea factible, con seguimiento, comunicados y actualizados según corresponda, "
      "teniendo en cuenta aspectos significativos, requisitos legales y otros, y riesgos y oportunidades. "
      "Mantiene información documentada sobre los objetivos.",
      "Objetivos y metas ambientales con indicador, responsable y plazo.",
      MANT, "Se debe mantener información documentada sobre los objetivos ambientales.",
      "Documento de objetivos y metas; indicadores; actas de seguimiento.",
      "Los objetivos son coherentes con la política, medibles, comunicados y con seguimiento vigente.",
      "Objetivos y metas ambientales.",
      "Verificar que los objetivos deriven de aspectos significativos y no sean solo declarativos."),
    R("6.2.2", "Planificación de acciones para lograr los objetivos ambientales",
      "Para cada objetivo, la organización determina qué se hará, qué recursos se requieren, quién será "
      "responsable, cuándo se completará, cómo se evaluarán los resultados (incluidos indicadores) y cómo se "
      "integrarán las acciones en los procesos de negocio.",
      "Programa ambiental con actividades, recursos, responsables, plazos e indicadores.",
      EVID, "No se exige un documento específico; el programa ambiental es la evidencia habitual.",
      "Programa ambiental; cronograma; presupuesto; reportes de avance.",
      "Cada objetivo tiene acciones, responsables, plazos, recursos e indicadores con avance registrado.",
      "Programa de gestión ambiental (recomendado).",
      "Comparar el avance reportado con evidencias en campo."),
    R("7.1", "Recursos",
      "La organización determina y proporciona los recursos necesarios para establecer, implementar, mantener "
      "y mejorar el SGA.",
      "Recursos humanos, financieros, tecnológicos e infraestructura asignados al SGA.",
      SIN, "No exige un documento específico.",
      "Presupuesto ambiental; asignación de personal; contratos; inversiones ejecutadas.",
      "Los recursos asignados son coherentes con los objetivos y las acciones planificadas.",
      "Evidencia de presupuesto o asignación de recursos (recomendada).",
      "Verificar que las acciones del programa ambiental cuenten con recursos reales."),
    R("7.2", "Competencia",
      "La organización determina la competencia necesaria de las personas que afectan su desempeño ambiental "
      "y su capacidad de cumplir obligaciones, asegura esa competencia (educación, formación o experiencia), "
      "determina necesidades de formación asociadas a sus aspectos y al SGA, toma acciones para adquirirla y "
      "evalúa su eficacia. Conserva información documentada como evidencia.",
      "Perfiles de competencia, plan de capacitación y registros de formación y de evaluación de eficacia.",
      CONS, "Se debe conservar información documentada como evidencia de la competencia.",
      "Perfiles de puesto; plan y registros de capacitación; certificados; evaluaciones de eficacia.",
      "Las personas con impacto ambiental tienen competencia demostrada y la eficacia de la formación se evalúa.",
      "Registros de competencia y capacitación.",
      "Revisar una muestra de personal en puestos críticos (residuos, emergencias, operación de equipos)."),
    R("7.3", "Toma de conciencia",
      "Las personas bajo el control de la organización conocen la política ambiental, los aspectos "
      "significativos e impactos asociados, su contribución a la eficacia del SGA y las consecuencias de no "
      "cumplir los requisitos.",
      "Sensibilización del personal propio y de contratistas sobre la política, aspectos significativos y su rol.",
      EVID, "No se exige un documento específico; se evidencia con registros de inducción o charlas.",
      "Registros de inducción y charlas; entrevistas al personal; material de sensibilización.",
      "El personal entrevistado conoce la política, los aspectos significativos y su contribución.",
      "Registros de sensibilización (recomendado).",
      "Priorizar entrevistas al personal operativo antes que la revisión de listas de asistencia."),
    R("7.4.1", "Comunicación – Generalidades",
      "La organización establece, implementa y mantiene los procesos de comunicación interna y externa "
      "pertinentes al SGA, definiendo qué, cuándo, a quién y cómo comunicar, considerando sus requisitos "
      "legales y asegurando que la información sea coherente y fiable. Responde a las comunicaciones "
      "pertinentes y conserva información documentada como evidencia de sus comunicaciones, según corresponda.",
      "Procedimiento o matriz de comunicaciones y registro de las comunicaciones relevantes.",
      CONS, "Se debe conservar información documentada como evidencia de las comunicaciones, según corresponda.",
      "Matriz o procedimiento de comunicaciones; registro de comunicaciones recibidas y emitidas; respuestas.",
      "El proceso define qué, cuándo, a quién y cómo; hay evidencia de comunicaciones y de sus respuestas.",
      "Matriz/procedimiento de comunicación y registros de comunicaciones.",
      "Verificar tratamiento de quejas y consultas externas."),
    R("7.4.2", "Comunicación interna",
      "La organización comunica internamente la información pertinente al SGA entre sus niveles y funciones, "
      "incluidos los cambios, y asegura que el proceso permita a las personas contribuir a la mejora continua.",
      "Canales internos de comunicación ambiental (reuniones, carteleras, boletines, buzones).",
      EVID, "No se exige un documento específico.",
      "Actas de reuniones; comunicados internos; boletines; carteleras; buzón de sugerencias.",
      "Existen canales y evidencias de comunicación interna que permiten al personal aportar a la mejora.",
      "Evidencias de comunicación interna (recomendado).", "Preguntar al personal cómo comunica un problema ambiental."),
    R("7.4.3", "Comunicación externa",
      "La organización comunica externamente la información pertinente al SGA según lo establecido en sus "
      "procesos de comunicación y según lo exigen sus requisitos legales y otros requisitos.",
      "Reportes a autoridades, comunicación con comunidad, clientes, proveedores y otras partes interesadas.",
      EVID, "No se exige un documento específico; las comunicaciones se evidencian como en 7.4.1.",
      "Reportes a autoridades; cartas; correos; informes de monitoreo presentados; comunicados.",
      "Las comunicaciones externas exigidas se realizan, son coherentes y están evidenciadas.",
      "Reportes y cargos de presentación a entidades (recomendado).",
      "Cruzar con la matriz legal los reportes periódicos obligatorios."),
    R("7.5.1", "Información documentada – Generalidades",
      "El SGA incluye la información documentada exigida por la norma y la que la organización determina como "
      "necesaria para su eficacia. El nivel de detalle depende del tamaño, la complejidad de procesos y la "
      "competencia del personal.",
      "Define el universo documental del SGA. Un listado maestro de documentos es una práctica recomendada.",
      EVID, "No exige un documento específico; el listado maestro es la evidencia habitual.",
      "Listado maestro de documentos y registros.",
      "Se distinguen los documentos exigidos por la norma de los determinados por la organización.",
      "Listado maestro de información documentada (recomendado).",
      "No exigir procedimientos que la norma no pide; evaluar si la documentación es suficiente para operar con confianza."),
    R("7.5.2", "Información documentada – Creación y actualización",
      "Al crear y actualizar la información documentada, la organización asegura una identificación y "
      "descripción adecuadas (título, fecha, autor, código), un formato y medio apropiados, y la revisión y "
      "aprobación de su idoneidad y adecuación.",
      "Reglas de codificación, formato, revisión y aprobación de los documentos del SGA.",
      EVID, "No exige un documento específico; es habitual un procedimiento de control documental.",
      "Procedimiento de control de documentos; encabezados con código y versión; registros de aprobación.",
      "Los documentos muestran identificación, versión y aprobación; se revisan y actualizan.",
      "Procedimiento o instructivo de control documental (recomendado).",
      "Muestrear documentos y comprobar aprobación, versión y vigencia."),
    R("7.5.3", "Información documentada – Control",
      "La información documentada se controla para que esté disponible y sea idónea donde y cuando se necesite, "
      "y esté protegida adecuadamente. Se controlan distribución, acceso, recuperación y uso; almacenamiento y "
      "preservación (incluida legibilidad); control de cambios (versiones); conservación y disposición; y la "
      "información documentada de origen externo que la organización considere necesaria.",
      "Control de versiones, accesos, almacenamiento, retención y disposición de documentos y registros.",
      EVID, "No exige un documento específico; se demuestra con controles operando (p. ej. listado maestro y tablas de retención).",
      "Listado maestro; tabla de retención; control de copias; respaldos; documentos externos identificados.",
      "No existen documentos obsoletos en uso; hay control de cambios y protección de la información.",
      "Listado maestro y tabla de retención de registros (recomendado).",
      "Buscar versiones obsoletas en los puntos de uso."),
    R("8.1", "Planificación y control operacional",
      "La organización establece, implementa, controla y mantiene los procesos necesarios para cumplir los "
      "requisitos del SGA y las acciones de 6.1 y 6.2, fijando criterios operacionales y controles. Controla "
      "los cambios planificados, revisa las consecuencias de los cambios no previstos, y asegura que los "
      "procesos contratados externamente estén controlados o influenciados. Con perspectiva de ciclo de vida, "
      "aborda los requisitos ambientales en diseño, compras y comunicación a proveedores y contratistas, y "
      "considera la información sobre impactos de transporte, uso y tratamiento final. Mantiene información "
      "documentada en la medida necesaria para tener confianza en que los procesos se ejecutan según lo planificado.",
      "Procedimientos, instructivos y controles operacionales de los aspectos significativos (residuos, efluentes, "
      "emisiones, sustancias peligrosas, proveedores, etc.).",
      MANT, "Se debe mantener información documentada en la medida necesaria para confiar en que los procesos se ejecutan según lo planificado.",
      "Procedimientos e instructivos operativos; registros de control; criterios para proveedores y contratistas; gestión de cambios.",
      "Cada aspecto significativo tiene un control operacional definido, vigente y aplicado en campo.",
      "Procedimientos/instructivos de control operacional de los aspectos significativos.",
      "Contrastar el documento con la práctica en campo; incluir contratistas."),
    R("8.2", "Preparación y respuesta ante emergencias",
      "La organización establece, implementa y mantiene los procesos para prepararse y responder ante las "
      "situaciones de emergencia potenciales identificadas en 6.1.1: planifica la respuesta, responde a "
      "emergencias reales, previene o mitiga consecuencias, prueba periódicamente la respuesta, revisa los "
      "procesos tras emergencias o pruebas y proporciona información y formación a las partes interesadas "
      "pertinentes. Mantiene información documentada en la medida necesaria.",
      "Plan de contingencias ambientales, simulacros y revisión posterior a pruebas o incidentes.",
      MANT, "Se debe mantener información documentada en la medida necesaria (plan de respuesta); los registros de simulacros son la evidencia recomendada.",
      "Plan de contingencia/emergencias; registros de simulacros; informes de incidentes; capacitación; inventario de recursos.",
      "Las emergencias identificadas tienen respuesta planificada, probada y revisada.",
      "Plan de preparación y respuesta ante emergencias ambientales.",
      "Verificar coherencia con emergencias identificadas en 6.1.1/6.1.2 y evidencias de simulacros."),
    R("9.1.1", "Seguimiento, medición, análisis y evaluación – Generalidades",
      "La organización determina qué se necesita seguir y medir, los métodos, los criterios e indicadores, "
      "cuándo se realiza el seguimiento y cuándo se analizan y evalúan los resultados. Asegura que los equipos "
      "estén calibrados o verificados, evalúa el desempeño ambiental y la eficacia del SGA, comunica la "
      "información pertinente y conserva información documentada como evidencia de los resultados.",
      "Programa de monitoreo con indicadores, métodos, frecuencias, equipos calibrados y análisis de resultados.",
      CONS, "Se debe conservar información documentada como evidencia de los resultados y de la calibración o verificación de equipos.",
      "Plan de monitoreo; informes de monitoreo; certificados de calibración; tableros de indicadores.",
      "Se mide lo determinado, con métodos y frecuencias definidos, equipos confiables y resultados analizados.",
      "Plan de seguimiento y medición, registros de resultados y de calibración.",
      "Verificar vigencia de certificados de calibración y análisis de tendencias."),
    R("9.1.2", "Evaluación del cumplimiento",
      "La organización establece, implementa y mantiene un proceso para evaluar el cumplimiento de sus "
      "requisitos legales y otros, determina la frecuencia, toma acciones si es necesario y mantiene el "
      "conocimiento de su estado de cumplimiento. Conserva información documentada de los resultados.",
      "Evaluación periódica del cumplimiento de la matriz legal, con resultados y acciones.",
      CONS, "Se debe conservar información documentada de los resultados de la evaluación del cumplimiento.",
      "Registros de evaluación de cumplimiento legal; informes; planes de acción asociados.",
      "La evaluación se realiza con la frecuencia definida, cubre todos los requisitos y genera acciones.",
      "Registro de evaluación del cumplimiento legal y otros requisitos.",
      "Seleccionar obligaciones de la matriz legal y verificar su evidencia real de cumplimiento."),
    R("9.2.1", "Auditoría interna – Generalidades",
      "La organización realiza auditorías internas a intervalos planificados para determinar si el SGA "
      "cumple sus propios requisitos y los de la norma, y si se implementa y mantiene eficazmente.",
      "Auditorías internas planificadas del SGA.",
      SIN, "No exige un documento específico; la evidencia está en el programa y los informes (9.2.2).",
      "Programa y plan de auditoría; informes de auditoría.",
      "Se realizan auditorías internas a intervalos planificados que cubren todo el SGA.",
      "Ver 9.2.2.", "Verificar que se haya auditado todo el alcance en el ciclo definido."),
    R("9.2.2", "Programa de auditoría interna",
      "La organización planifica, establece, implementa y mantiene un programa de auditoría interna que "
      "incluye frecuencia, métodos, responsabilidades, requisitos de planificación e informes; considera la "
      "importancia ambiental de los procesos, los cambios y los resultados de auditorías previas; define "
      "criterios y alcance de cada auditoría; selecciona auditores que aseguren objetividad e imparcialidad; "
      "y asegura que los resultados se informen a la dirección pertinente. Conserva información documentada "
      "como evidencia del programa y de los resultados.",
      "Programa anual de auditorías, planes e informes, con auditores competentes e imparciales.",
      CONS, "Se debe conservar información documentada como evidencia de la implementación del programa y de los resultados.",
      "Programa de auditoría; planes; informes; registros de competencia de auditores; seguimiento de hallazgos.",
      "El programa se cumple, los auditores son imparciales y los resultados se comunican y gestionan.",
      "Programa e informes de auditoría interna.",
      "Verificar imparcialidad del auditor y cierre de hallazgos previos."),
    R("9.3", "Revisión por la dirección",
      "La alta dirección revisa el SGA a intervalos planificados. Considera el estado de acciones previas, los "
      "cambios en el contexto, necesidades, obligaciones, aspectos y riesgos, el logro de objetivos, el "
      "desempeño ambiental (no conformidades, seguimiento, cumplimiento, auditorías), la suficiencia de "
      "recursos, las comunicaciones de partes interesadas y las oportunidades de mejora. Las salidas incluyen "
      "conclusiones sobre conveniencia, adecuación y eficacia, decisiones de mejora y acciones. Conserva "
      "información documentada como evidencia.",
      "Acta o informe de revisión por la dirección con entradas y salidas, y decisiones con seguimiento.",
      CONS, "Se debe conservar información documentada como evidencia de los resultados de las revisiones por la dirección.",
      "Acta de revisión por la dirección; presentaciones; decisiones y acciones derivadas.",
      "La revisión incluye todas las entradas exigidas, produce decisiones y se realiza con la frecuencia definida.",
      "Acta/informe de revisión por la dirección.",
      "Verificar que las entradas exigidas estén realmente tratadas y que las decisiones tengan seguimiento."),
    R("10.1", "Mejora – Generalidades",
      "La organización determina oportunidades de mejora e implementa las acciones necesarias para lograr los "
      "resultados previstos del SGA.",
      "Identificación y aprovechamiento de oportunidades de mejora del SGA.",
      SIN, "No exige un documento específico.",
      "Registro de oportunidades de mejora; resultados de auditorías y revisiones; propuestas implementadas.",
      "Hay oportunidades identificadas e implementadas con resultados.",
      "Registro de oportunidades de mejora (recomendado).", "Buscar mejoras reales, no solo declaraciones."),
    R("10.2", "No conformidad y acción correctiva",
      "Ante una no conformidad, la organización reacciona, la controla y corrige, y hace frente a sus "
      "consecuencias; evalúa la necesidad de acciones para eliminar las causas (revisando la no conformidad, "
      "determinando causas y verificando si existen otras similares); implementa las acciones, revisa su "
      "eficacia y, si es necesario, modifica el SGA. Conserva información documentada como evidencia de la "
      "naturaleza de las no conformidades, las acciones tomadas y sus resultados.",
      "Procedimiento y registros de no conformidades y acciones correctivas con análisis de causa y eficacia.",
      CONS, "Se debe conservar información documentada de la naturaleza de las no conformidades, las acciones y sus resultados.",
      "Registro de no conformidades; análisis de causa; acciones correctivas; verificación de eficacia.",
      "Las no conformidades se corrigen, se analizan sus causas y se verifica la eficacia de las acciones.",
      "Registro de no conformidades y acciones correctivas.",
      "Verificar cierre con evidencia y verificación de eficacia, no solo cierre administrativo."),
    R("10.3", "Mejora continua",
      "La organización mejora continuamente la conveniencia, adecuación y eficacia del SGA para mejorar su "
      "desempeño ambiental.",
      "Tendencia positiva del desempeño ambiental y del SGA demostrable en el tiempo.",
      SIN, "No exige un documento específico.",
      "Tendencias de indicadores; objetivos alcanzados; resultados de revisión por la dirección; acciones de mejora.",
      "Existe evidencia de mejora del SGA y del desempeño ambiental en el tiempo.",
      "Análisis de tendencias de indicadores (recomendado).", "Evaluar tendencias de varios periodos."),
]


# --------------------------------------------------------------------------
# Derivación de la edición 2026 (cambios reportados; VALIDAR contra la norma oficial)
# --------------------------------------------------------------------------
def _derive_2026(rows):
    rows = copy.deepcopy(rows)
    by = {r["numeral"]: r for r in rows}

    by["2"]["descripcion"] = ("Capítulo de referencias normativas. Confirmar su contenido en la copia oficial "
                              "de ISO 14001:2026 (en 2015 no contenía referencias obligatorias).")
    by["4.1"]["descripcion"] += (" [2026] La edición amplía el conjunto de condiciones ambientales a considerar "
                                 "(p. ej. cambio climático, contaminación, disponibilidad de recursos, "
                                 "biodiversidad y salud de los ecosistemas).")
    by["4.1"]["obs_auditor"] += " [2026] Verificar que el contexto considere el conjunto más amplio de condiciones ambientales."
    by["4.2"]["obs_auditor"] += " [2026] Fuentes secundarias reportan ajustes de redacción sobre partes interesadas pertinentes; validar."
    by["4.3"]["obs_auditor"] += " [2026] Fuentes secundarias reportan referencia al ciclo de vida en el alcance; validar."

    by["6.1.1"]["requisito"] = "Acciones para abordar riesgos y oportunidades – Generalidades"
    by["6.1.1"]["descripcion"] = (
        "La organización planifica el SGA considerando el contexto y las necesidades de las partes "
        "interesadas y establece los procesos necesarios para abordar los aspectos ambientales, los requisitos "
        "legales y otros, los riesgos y oportunidades y la planificación de acciones (6.1.2 a 6.1.5). Mantiene "
        "información documentada de esos procesos en la medida necesaria para confiar en que se ejecutan según "
        "lo planificado.")
    by["6.1.1"]["tipo_info"] = MANT
    by["6.1.1"]["info_documentada"] = ("Se debe mantener información documentada de los procesos necesarios "
                                       "(en la medida necesaria). La información de riesgos y oportunidades pasa a 6.1.4.")
    by["6.1.1"]["documentos"] = "Procedimiento o descripción del proceso de planificación del SGA."
    by["6.1.1"]["evidencias"] = "Procedimiento o descripción del proceso de planificación; registros de su aplicación."
    by["6.1.1"]["obs_auditor"] = ("[2026] Reestructurado: los riesgos y oportunidades se tratan ahora en 6.1.4. "
                                  "Numeración reportada por fuentes secundarias; validar.")

    by["6.1.2"]["descripcion"] += (" [2026] Se refuerza la perspectiva de ciclo de vida y la consideración de "
                                   "condiciones normales, anormales y de emergencia.")
    by["6.1.2"]["obs_auditor"] += " [2026] Verificar evidencia de que se consideró el ciclo de vida (no se exige un procedimiento específico)."

    # 6.1.4 pasa a ser 6.1.5 (Planificación de acciones)
    by["6.1.4"]["numeral"] = "6.1.5"
    by["6.1.4"]["obs_auditor"] = ("[2026] Numeral reportado por fuentes secundarias (antes 6.1.4); validar. "
                                  "Verificar vínculo con 6.3 (planificación de cambios).")

    nuevo_614 = R(
        "6.1.4", "Riesgos y oportunidades",
        "[2026] Sub-apartado dedicado a los riesgos y oportunidades que la organización determina como necesarios "
        "de abordar (asociados a aspectos ambientales, requisitos legales y otros, y otras cuestiones del SGA), "
        "con información documentada disponible sobre ellos.",
        "Registro o matriz de riesgos y oportunidades identificable y trazable al contexto (4.1, 4.2), aspectos (6.1.2) y obligaciones (6.1.3).",
        MANT, "Se debe mantener información documentada de los riesgos y oportunidades que necesitan abordarse (reportado por fuentes secundarias).",
        "Matriz/registro de riesgos y oportunidades; trazabilidad con contexto, aspectos y obligaciones.",
        "Los riesgos y oportunidades están identificados, documentados, son trazables y generan acciones.",
        "Matriz de riesgos y oportunidades ambientales.",
        "Numeral y alcance documental reportados por fuentes secundarias; validar contra ISO 14001:2026.")
    nuevo_63 = R(
        "6.3", "Planificación de los cambios",
        "[2026] Cuando la organización determina la necesidad de cambios en el SGA (o que lo pueden afectar), "
        "estos se llevan a cabo de manera planificada para que el sistema siga logrando sus resultados previstos.",
        "Gestión del cambio a nivel del SGA (alcance, procesos, instalaciones, proveedores, nueva información sobre aspectos o riesgos).",
        EVID, "Fuentes secundarias reportan que no se especifica información documentada; se recomienda evidenciar que los cambios se planificaron antes de ejecutarse.",
        "Registros de gestión del cambio; evaluación de riesgos del cambio; aprobaciones; actas.",
        "Los cambios que afectan al SGA se planifican, se evalúan sus consecuencias y se aprueban antes de implementarse.",
        "Registro de gestión de cambios (recomendado).",
        "Requisito nuevo en 2026 (reportado): no exigir un procedimiento formal si no hay documentación exigida; pedir evidencia de cambios planificados.")

    by["8.1"]["descripcion"] = (
        "La organización establece, implementa, controla y mantiene los procesos necesarios para cumplir los "
        "requisitos del SGA y las acciones planificadas, fijando criterios operacionales y controles. Controla "
        "los cambios planificados y revisa las consecuencias de los no previstos. [2026] Asegura que los "
        "procesos, productos y servicios suministrados externamente y pertinentes al SGA estén controlados o "
        "influenciados, definiendo el alcance de ese control. Con perspectiva de ciclo de vida, aborda los "
        "requisitos ambientales en diseño, compras y comunicación a proveedores y contratistas. Mantiene "
        "información documentada en la medida necesaria para confiar en que los procesos se ejecutan según lo planificado.")
    by["8.1"]["obs_auditor"] = ("[2026] El término 'procesos contratados externamente' se amplía a 'procesos, productos y "
                                "servicios suministrados externamente'. Verificar criterios y evidencias de control a proveedores; "
                                "validar redacción contra la norma oficial.")
    by["8.1"]["documentos"] = ("Procedimientos/instructivos de control operacional; criterios y evidencias de control "
                               "de procesos, productos y servicios suministrados externamente.")

    by["9.2.2"]["info_documentada"] += (" Fuentes secundarias reportan además que el programa de auditoría debe estar "
                                        "disponible como información documentada; validar.")
    by["9.2.2"]["obs_auditor"] += " [2026] Validar si el programa de auditoría debe mantenerse documentado."

    rows += [nuevo_614, nuevo_63]
    return rows


def _key(num):
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[.\-\s]+", num) if p)


def build_rows():
    out = []
    for norma, rows, fuente in (
        ("ISO 14001:2026", _derive_2026(ROWS_2015), FUENTE_2026),
        ("ISO 14001:2015", copy.deepcopy(ROWS_2015), FUENTE_2015),
    ):
        rows = sorted(rows, key=lambda r: _key(r["numeral"]))
        for i, r in enumerate(rows, start=1):
            cap = CAPITULOS[r["numeral"].split(".")[0]]
            out.append({
                "Norma": norma, "Orden": i, "Numeral": r["numeral"], "Capítulo": cap,
                "Requisito": r["requisito"], "Descripción técnica": r["descripcion"],
                "Interpretación práctica": r["interpretacion"],
                "Tipo de requisito": "Informativo" if r["tipo_info"] == INF else "Requisito",
                "Tipo de información": r["tipo_info"],
                "Información documentada exigida": r["info_documentada"],
                "Evidencias que demuestran cumplimiento": r["evidencias"],
                "Aplicabilidad": r["aplicabilidad"],
                "Criterios de evaluación": r["criterios"],
                "Documentos que deberían existir": r["documentos"],
                "Observaciones para el auditor": r["obs_auditor"],
                "Estado de validación": "Pendiente de validación",
                "Fuente": fuente,
            })
    return out


def main():
    rows = build_rows()
    headers = list(rows[0].keys())
    wb = Workbook()
    ws = wb.active
    ws.title = "Catalogo"
    ws.append(headers)
    for r in rows:
        ws.append([r[h] for h in headers])
    head_fill = PatternFill("solid", start_color="14532D")
    for c in ws[1]:
        c.font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
        c.fill = head_fill
        c.alignment = Alignment(wrap_text=True, vertical="center")
    widths = [16, 7, 10, 28, 40, 70, 50, 14, 22, 50, 50, 20, 50, 40, 50, 22, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=9)
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = ws.dimensions

    leeme = wb.create_sheet("LEEME")
    lines = [
        "CATÁLOGO DE REQUISITOS ISO 14001 – INSTRUCCIONES",
        "",
        "1. Hoja 'Catalogo': una fila por requisito. La aplicación la importa por nombre de columna.",
        "2. Columnas obligatorias para importar: Norma, Numeral, Requisito, Tipo de información.",
        "3. Valores válidos de 'Tipo de información': " + " | ".join(
            ["Obligatoria – mantener", "Obligatoria – conservar", "Evidencia recomendada",
             "Sin documento específico", "Informativo"]),
        "4. 'Estado de validación': 'Pendiente de validación' o 'Validado'. Cámbielo a 'Validado' solo después de "
        "cotejar la fila con una copia legítima de la norma.",
        "5. Este catálogo contiene paráfrasis y resúmenes técnicos; no reproduce el texto de la norma.",
        "6. ISO 14001:2026 (edición 4) fue publicada en abril de 2026 (fuente: ISO). La numeración de los nuevos "
        "subapartados (6.1.4, 6.1.5, 6.3) proviene de fuentes secundarias y DEBE validarse con la norma oficial.",
        "7. Puede reemplazar este catálogo por el suyo (misma estructura de columnas) desde la aplicación.",
        "8. Regenerar este archivo: python scripts/build_catalog.py",
    ]
    for i, t in enumerate(lines, start=1):
        leeme.cell(row=i, column=1, value=t).font = Font(name="Arial", size=10, bold=(i == 1))
    leeme.column_dimensions["A"].width = 150
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    n15 = sum(1 for r in rows if r["Norma"] == "ISO 14001:2015")
    n26 = sum(1 for r in rows if r["Norma"] == "ISO 14001:2026")
    print(f"Catálogo generado: {OUT}  (2015: {n15} filas, 2026: {n26} filas)")


if __name__ == "__main__":
    sys.exit(main())
