# Manual de usuario

Este manual está pensado para personas sin conocimientos de programación. Siga los pasos en orden la primera vez.

## 0. Antes de empezar

* Si la aplicación pide contraseña, solicítela a quien la administra.
* El menú lateral izquierdo tiene 9 secciones. Arriba del menú se elige la **evaluación activa**: todo lo que vea y edite pertenece a ella.
* **Pruebe primero con datos ficticios:** *Configuración y copias de seguridad → Datos de demostración → Crear evaluación de demostración*.
  Todo queda marcado como **[DEMO]**. Luego puede eliminarla desde la misma pestaña.

## 1. Registrar una organización

1. Menú **Datos de la organización → Nueva evaluación**.
2. Complete los campos marcados con \* (nombre de la evaluación, versión de la norma, razón social, RUC de 11 dígitos, alcance del SGA, evaluador, fecha) y los demás que conozca.
3. **Versión de la norma:** *ISO 14001:2026* (vigente) o *ISO 14001:2015* (evaluaciones de transición). No se puede cambiar después; para evaluar otra edición cree una evaluación nueva.
4. Pulse **Crear evaluación**. El sistema carga la matriz con todos los requisitos de esa edición.
5. Para corregir datos más adelante: pestaña **Editar evaluación activa**. Para ver o abrir evaluaciones anteriores: **Evaluaciones registradas**.

## 2. Revisar el catálogo de requisitos

Menú **Catálogo de requisitos ISO**. Muestra, por numeral, qué exige la norma (resumen técnico), qué **información documentada** exige y de qué tipo:

| Tipo | Significado |
|---|---|
| Obligatoria – mantener | La norma exige un documento vigente y controlado. |
| Obligatoria – conservar | La norma exige un registro como evidencia. |
| Evidencia recomendada | No exige documento, pero conviene una evidencia. |
| Sin documento específico | Se demuestra con la implementación; **no** exija un procedimiento. |
| Informativo | Capítulos 1–3; no se evalúan. |

Todo el catálogo viene **«Pendiente de validación»**: cotéjelo con su copia legítima de la norma y marque cada fila como *Validado* en *Detalle y validación*, o importe su catálogo oficial en Excel.

## 3. Evaluar la matriz de cumplimiento

Menú **Matriz de cumplimiento documentario**.

* **Pestaña Matriz:** vista general con colores (🟢 cumple, 🟡 parcial, 🔴 no cumple, ⚪ no aplica, 🔵 pendiente). Use los filtros (numeral, capítulo, estado, responsable), «Solo requisitos pendientes» y «Ordenar por».
* **Pestaña Evaluar / editar requisito:**
  1. Elija el requisito (puede filtrar por capítulo). Lea «Qué exige este requisito».
  2. Registre el documento existente (código, nombre, versión, fecha de aprobación, responsable, ubicación). Si ya lo registró en *Gestión documentaria*, elíjalo en «Vincular documento» y se completarán los campos vacíos.
  3. Describa la evidencia y marque las **verificaciones** que realizó.
  4. Elija el estado y pulse **Guardar evaluación**.
  5. Adjunte los archivos de evidencia **debajo** del formulario (PDF, Office, imágenes, texto; máx. 5 MB).

**Reglas que el sistema aplica (y le explicará si algo falta):**

* **CUMPLE** requiere evidencia (texto o adjunto) + «Implementación verificada». Si el requisito exige documento: además documento existente + «Documento vigente verificado» + «Pertinencia verificada».
  Un documento por sí solo **no** basta.
* **NO APLICA** requiere justificación escrita.
* **CUMPLE PARCIALMENTE / NO CUMPLE:** se recomienda registrar observación, brecha, acción, responsable y fecha límite.
* **Agregar requisito:** pestaña *Agregar requisito* (no permite duplicados). *Sincronizar con catálogo* restituye requisitos que haya eliminado.
* **Eliminar:** dentro de la pestaña de edición; exige confirmación.

## 4. Gestión documentaria

Menú **Gestión documentaria**. Registre políticas, manuales, procedimientos, planes, matrices, registros, etc., con código (único), versión, fechas, responsable y los **requisitos ISO** que atiende.

* La **vigencia se calcula sola**: *Vencido* (próxima revisión pasada), *Próximo a vencer* (30 días o menos), *Pendiente de aprobación* (sin fecha de aprobación), *Obsoleto* (si marca «obsoleto/anulado»).
* Aparecen alertas de color y la lista de **documentos faltantes**: requisitos con información documentada obligatoria sin documento declarado en la matriz ni registrado con ese numeral.

## 5. Requisitos legales

Menú **Matriz de requisitos legales**. El sistema **no trae normas**: usted registra norma, código, artículo, entidad, obligación, actividad, evidencia, responsable, estado y **fuente**. Marque «Vigencia verificada» solo tras comprobarla en una fuente oficial. Puede importar/exportar por Excel.

## 6. Brechas y plan de acción

Menú **Brechas y plan de acción**.

1. Pestaña **Generar desde la matriz:** crea una brecha por cada requisito NO CUMPLE (prioridad sugerida Alta) o PARCIAL (Media), usando lo que usted escribió en la matriz. No inventa causas ni consecuencias; complételas usted.
2. Pestaña **Registro y edición:** complete causa, consecuencia, acción, responsable, fechas y avance (*Pendiente → En proceso → Implementada → Verificada → Cerrada*). Cerrar exige evidencia de cierre y verificación de eficacia.
3. Pestaña **Pendientes y vencidas:** lista automática, con las vencidas primero.

## 7. Dashboard

Menú **Inicio / Dashboard**: % de cumplimiento estricto (medidor), avance ponderado, incumplimiento, parcial, conteos, documentos y brechas, gráficos por estado y capítulo, ranking de capítulos con más deficiencias, requisitos críticos y acciones pendientes. Se actualiza solo al guardar cambios.

* **Peso del cumplimiento parcial:** deslizador (0 a 1). Con 0.5, cada requisito parcial cuenta como medio cumplido en el *avance ponderado*. No afecta al cumplimiento estricto.

## 8. Generar el informe

1. Menú **Informes**. Revise los avisos (datos faltantes, requisitos pendientes).
2. Pulse **GENERAR INFORME DE CUMPLIMIENTO DOCUMENTARIO**.
3. Descargue **PDF**, **Word** o **Excel**.

El informe tiene portada, índice, 21 apartados y anexos (matriz legal y evidencias). Las conclusiones y recomendaciones se redactan solo con los resultados registrados. Si faltan evaluaciones, el informe lo declara y marca sus cifras como parciales. Si cambia la matriz, genere el informe de nuevo.

## 9. Importar y exportar con Excel

* **Matriz:** pestaña *Importar / exportar* → descargue el Excel, edite estados/evidencias/observaciones/fechas (no cambie *Numeral ISO* ni *Requisito*) y súbalo. Se aplican **las mismas reglas** que en el formulario; las filas rechazadas se listan con el motivo. Para marcar CUMPLE desde Excel complete evidencia y las columnas «Verif.» con *Sí*.
* **Legal y catálogo:** misma mecánica en sus páginas.
* El libro completo (con resumen que se recalcula si cambia estados o el peso) se descarga desde **Informes**.

## 10. Copias de seguridad

Menú **Configuración y copias de seguridad**.

* **Preparar copia de seguridad → Descargar:** un ZIP con todo (incluye adjuntos). Hágalo con frecuencia, sobre todo si la app está en Streamlit Cloud sin base PostgreSQL.
* **Restaurar:** suba el ZIP y elija *Agregar como evaluaciones nuevas* (seguro) o *Reemplazar TODO* (pide escribir REEMPLAZAR).

## Preguntas frecuentes

**No me deja marcar CUMPLE.** Lea el mensaje en rojo: falta evidencia, una verificación o el documento existente.
**¿Por qué los capítulos 1–3 no cuentan?** Son informativos; no contienen requisitos auditables.
**¿Por qué el % cumplimiento no baja cuando hay pendientes?** Los pendientes no se cuentan como cumplidos ni como incumplidos: se informan aparte. Revise «Avance de la evaluación».
**Perdí mis datos en Streamlit Cloud.** Estaba usando el disco temporal. Restaure su último respaldo y configure PostgreSQL (ver README).
