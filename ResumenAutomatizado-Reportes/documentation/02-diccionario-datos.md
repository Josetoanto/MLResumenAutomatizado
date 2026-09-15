# Diccionario de Datos

> **Proyecto:** ResumenAutomatizado-Reportes
> **Alcance:** campos de las entidades de dominio, esquemas de API y estructura interna de `datos_extraidos`.

Convenciones de tipos en este documento:

- `int`, `str`, `float`, `bool`, `date`, `datetime`: tipos estándar de Python.
- `list[T]`: lista de elementos de tipo `T`.
- `dict[str, T]`: mapa de cadenas a valores de tipo `T`.
- `Optional[T]`: el campo puede ser `null`.

## 1. Entidad `Reporte`

Tabla: `reportes`.

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK, autogenerado | Identificador único | `1` |
| `nombre_archivo` | str | no | extensión `.pdf` | Nombre original del archivo cargado | `reporte_enero_2026.pdf` |
| `fecha_reporte` | date | no | derivado de `creationDate` del PDF | Fecha del reporte | `2026-01-15` |
| `periodo` | str | no | formato `YYYY-MM`, indexado | Clasificación mensual | `2026-01` |
| `municipio_area` | str | no | primer token del texto | Municipio o área del reporte | `Centro` |
| `hash_archivo` | str | no | SHA-256 (64 hex), indexado, único por contenido | Huella de deduplicación | `a3f5d2...` |
| `estado_procesamiento` | str | no | enum informal: `pendiente` / `procesando` / `completado` / `error: <msg>` | Ciclo de procesamiento | `completado` |
| `estado_aprobacion` | str | no | enum: `borrador` / `en_revision` / `aprobado` / `rechazado`, default `borrador` | Aprobación humana del informe de área | `aprobado` |
| `creado_en` | datetime | no | default `datetime.now()` | Marca de creación | `2026-01-15T10:31:02` |

## 2. Entidad `Plantilla`

Tabla: `plantillas`.

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK, autogenerado | Identificador único | `1` |
| `nombre` | str | no | único, indexado | Nombre de la plantilla | `Reporte Municipal Mensual` |
| `columnas_esperadas` | list[str] | no | JSON, default `[]` | Columnas que se esperan en la tabla | `["Concepto", "Presupuesto", "Ejecutado", "Pct"]` |
| `patrones_regex` | dict[str, str] | no | JSON, default `{}` | Clave = campo, valor = regex | `{"periodo": "\\d{4}-\\d{2}"}` |
| `ejemplo_pdf` | str | sí | ruta del sistema | PDF de referencia | `data/pdfs/ejemplo_...pdf` |
| `version` | int | no | default `1` | Versión de la plantilla | `1` |

## 3. Entidad `Extraccion`

Tabla: `extracciones`.

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK, autogenerado | Identificador único | `3` |
| `reporte_id` | int | no | indexado, FK → `reportes.id` | Reporte asociado | `1` |
| `datos_extraidos` | dict | no | JSON, ver §7 | Datos completos de la extracción | `{ "texto_completo": ... }` |
| `confianza_ocr` | float | no | `0.0 <= x <= 1.0` | Confianza del método de extracción | `0.9` |
| `tiempo_procesamiento` | float | no | `>= 0` | Segundos de procesamiento | `0.18` |

## 4. Entidad `KPI`

Tabla: `kpis`.

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK, autogenerado | Identificador único | `11` |
| `reporte_id` | int | no | indexado, FK → `reportes.id` | Reporte fuente | `1` |
| `nombre_kpi` | str | no | convención `total_`/`promedio_`/`variacion_` | Nombre de la métrica | `total_Presupuesto` |
| `valor` | float | no | 2 decimales | Valor de la métrica | `4350000.0` |
| `unidad` | str | no | `unidades` o `%` | Unidad de medida | `unidades` |
| `periodo` | str | no | formato `YYYY-MM`, indexado | Periodo al que pertenece | `2026-01` |
| `calculado_en` | datetime | no | default `datetime.now()` | Marca de cálculo | `2026-01-15T10:31:05` |

### 4.1 Convención de nombres de KPIs

| Prefijo | Regla | Unidad | Agregación |
| --- | --- | --- | --- |
| `total_<columna>` | Suma de la columna numérica | `unidades` | suma |
| `promedio_<columna>` | Media aritmética de la columna | `unidades` | promedio |
| `variacion_<columna>` | `((último - primero) / |primero|) * 100` | `%` | promedio |
| `variacion_<kpi>` | `((actual - previo) / |previo|) * 100` desde `kpis_anterior` | `%` | promedio |
| `num_palabras_texto` | `len(texto_completo.split())` | `palabras` | suma |

## 5. Entidad `Resumen`

Tabla: `resumenes`.

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK, autogenerado | Identificador único | `2` |
| `periodo_inicio` | str | no | formato `YYYY-MM` | Inicio del rango | `2026-01` |
| `periodo_fin` | str | no | formato `YYYY-MM`, `inicio <= fin` | Fin del rango | `2026-03` |
| `reportes_incluidos` | list[int] | no | JSON, IDs válidos | Reportes cubiertos | `[1, 2, 3]` |
| `kpis_consolidados` | dict | no | JSON, `{nombre: {valor, unidad}}` | KPIs agregados | `{"total_Presupuesto": {"valor": "13460000.00", "unidad": "unidades"}}` |
| `texto_narrativo` | str | no | Markdown | Resumen generado | `## Resumen General ...` |
| `modelo_llm_usado` | str | no | identificador del modelo | Modelo LLM utilizado | `gpt-4o-mini` |
| `creado_en` | datetime | no | default `datetime.now()` | Marca de generación | `2026-04-01T09:00:00` |

## 6. Esquemas de la API

Fuente: `app/infrastructure/api/schemas.py`.

### 6.1 `ReporteResponse`

| Campo | Tipo | Origen |
| --- | --- | --- |
| `id` | int | `Reporte.id` |
| `nombre_archivo` | str | `Reporte.nombre_archivo` |
| `fecha_reporte` | str (ISO) | `fecha_reporte` serializado como `YYYY-MM-DD` |
| `periodo` | str | `Reporte.periodo` |
| `municipio_area` | str | `Reporte.municipio_area` |
| `hash_archivo` | str | `Reporte.hash_archivo` |
| `estado_procesamiento` | str | `Reporte.estado_procesamiento` |
| `estado_aprobacion` | str | `Reporte.estado_aprobacion` |
| `creado_en` | datetime | `Reporte.creado_en` |

### 6.2 `ExtraccionResponse`

| Campo | Tipo | Origen |
| --- | --- | --- |
| `id` | int | `Extraccion.id` |
| `reporte_id` | int | `Extraccion.reporte_id` |
| `datos_extraidos` | dict | `Extraccion.datos_extraidos` |
| `confianza_ocr` | float | `Extraccion.confianza_ocr` |
| `tiempo_procesamiento` | float | `Extraccion.tiempo_procesamiento` |

### 6.3 `KPIResponse` y `KPIsResponse`

`KPIResponse`: `id`, `reporte_id`, `nombre_kpi`, `valor`, `unidad`, `periodo`, `calculado_en`.
`KPIsResponse`: `kpis: list[KPIResponse]`, `total: int`.

### 6.4 `ResumenGenerarRequest`

| Campo | Tipo | Ejemplo |
| --- | --- | --- |
| `periodo_inicio` | str (`YYYY-MM`) | `2026-01` |
| `periodo_fin` | str (`YYYY-MM`) | `2026-03` |

### 6.5 `ResumenResponse`

`id`, `periodo_inicio`, `periodo_fin`, `reportes_incluidos`, `kpis_consolidados`, `texto_narrativo`, `modelo_llm_usado`, `creado_en`.

### 6.6 `HealthResponse`

| Campo | Tipo | Ejemplo |
| --- | --- | --- |
| `status` | str | `ok` |
| `service` | str | `resumen-automatizado-reportes` |
| `database` | str | `ok` / `error` |
| `modelo` | str | `resumen-plantilla` |
| `stage` | str | `latest` |

## 6bis. Esquemas de la API — módulo IA POA

### 6bis.1 `MaestroCreate` / `MaestroResponse`

`MaestroCreate`: `nombre`, `tipo_informe` (`institucional`), `periodo_origen` (`""`), `contenido_texto`, `secciones_esperadas: list[str]` (`[]`).
`MaestroResponse`: añade `id`, `activo`, `creado_en`.

### 6bis.2 Peticiones de IA

| Esquema | Campos |
| --- | --- |
| `MejorarRequest` | `reporte_id: int` |
| `EvaluarRequest` | `reporte_id: int`, `documento_maestro_id: int` |
| `ConsolidarRequest` | `periodo_inicio`, `periodo_fin`, `tipo` (`cuatrimestral`/`anual`) |
| `AprobacionReporteRequest` | `estado: str` |
| `AprobarPropuestaRequest` | `texto_editado: str?`, `usuario_revisor: str?` |
| `RechazarPropuestaRequest` | `motivo: str`, `usuario_revisor: str?` |

### 6bis.3 `PropuestaResponse`

`id`, `reporte_id?`, `tipo`, `periodo_inicio?`, `periodo_fin?`, `reportes_incluidos`, `texto_original`, `texto_propuesto`, `cambios`, `estado`, `texto_editado_humano?`, `motivo_rechazo?`, `usuario_revisor?`, `modelo_llm_usado`, `creado_en`, `aprobado_en?`.

### 6bis.4 `EvaluacionResponse`

`id`, `reporte_id`, `documento_maestro_id`, `puntaje_estructura`, `puntaje_redaccion`, `puntaje_coherencia`, `puntaje_global`, `secciones_esperadas`, `secciones_presentes`, `secciones_omitidas`, `secciones_extra`, `parrafos_inconsistentes`, `veredicto`, `resumen_analisis`, `modelo_llm_usado`, `creado_en`.

## 6ter. Nuevas entidades IA POA

### 6ter.1 `DocumentoMaestro` — tabla `documento_maestros`

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK | Identificador único | `1` |
| `nombre` | str | no | indexado | Nombre del maestro | `maestro-2024` |
| `tipo_informe` | str | no | default `institucional` | Tipo de informe maestro | `anual` |
| `periodo_origen` | str | sí | | Periodo de procedencia | `2024` |
| `contenido_texto` | str | no | texto extraído o pegado | Contenido de referencia | `Informe institucional ...` |
| `secciones_esperadas` | list[str] | no | JSON, default `[]` | Secciones que debe tener cada informe | `["Contexto", "Avances"]` |
| `activo` | bool | no | default `true` | Maestro vigente | `true` |
| `creado_en` | datetime | no | default `now()` | Marca de registro | `2026-09-01T09:00:00` |

### 6ter.2 `PropuestaIA` — tabla `propuestas_ia`

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK | Identificador único | `1` |
| `reporte_id` | int | sí | indexado | Reporte de área (mejora) | `5` |
| `tipo` | str | no | `mejora_informe` / `consolidacion_institucional` | Tipo de propuesta | `mejora_informe` |
| `periodo_inicio` / `periodo_fin` | str | sí | `YYYY-MM` | Rango (consolidación) | `2026-01` |
| `reportes_incluidos` | list[int] | no | JSON | IDs agrupados | `[5, 6, 7]` |
| `texto_original` | str | no | | Texto fuente | `Contexto: ...` |
| `texto_propuesto` | str | no | | Borrador de la IA | `# Informe POA ...` |
| `cambios` | list[dict] | no | JSON | Cambios propuestos | `[{"tipo": "redaccion", ...}]` |
| `estado` | str | no | `propuesta`/`en_revision`/`aprobado`/`rechazado` | Estado de la propuesta | `propuesta` |
| `texto_editado_humano` | str | sí | | Texto final aprobado | `Versión final revisada` |
| `motivo_rechazo` | str | sí | | Motivo del rechazo | `Faltan indicadores` |
| `usuario_revisor` | str | sí | | Persona que revisó | `ana.plan` |
| `modelo_llm_usado` | str | no | | Modelo generador | `gpt-4o-mini` |
| `creado_en` / `aprobado_en` | datetime | — | | Marcas de tiempo | — |

### 6ter.3 `EvaluacionInforme` — tabla `evaluaciones_informes`

| Campo | Tipo | Nulo | Restricciones | Descripción | Ejemplo |
| --- | --- | --- | --- | --- | --- |
| `id` | int | no | PK | Identificador único | `1` |
| `reporte_id` | int | no | indexado | Informe evaluado | `5` |
| `documento_maestro_id` | int | no | FK maestro | Maestro usado | `1` |
| `puntaje_*` (estructura/redacción/coherencia/global) | float | no | 0-100 | Métricas de la evaluación | `94.4` |
| `secciones_esperadas` / `presentes` / `omitidas` / `extra` | list[str] | no | JSON | Cumplimiento de estructura | `["Contexto", ...]` |
| `parrafos_inconsistentes` | list[dict] | no | JSON | Párrafos marcados | `[{"parrafo": "...", "razon": "corto"}]` |
| `veredicto` | str | no | `aprobar`/`corregir`/`rechazar` | Veredicto preliminar | `aprobar` |
| `resumen_analisis` | str | no | | Comentario breve | `Buen cumplimiento` |
| `modelo_llm_usado` | str | no | | Modelo evaluador | `gpt-4o-mini` |
| `creado_en` | datetime | no | default `now()` | Marca de evaluación | `2026-09-14T10:00:00` |

## 7. Estructura interna de `datos_extraidos`

| Clave | Tipo | Descripción | Ejemplo |
| --- | --- | --- | --- |
| `metadata` | dict | Metadatos del PDF (`titulo`, `autor`, `materia`, `palabras_clave`, `num_paginas`, `fecha_creacion`) | `{"titulo": "Reporte de Ingresos ... Enero 2026"}` |
| `num_paginas` | int | Número de páginas | `1` |
| `texto_completo` | str | Texto nativo u OCR concatenado | `"Reporte de Ingresos ... 94%"` |
| `paginas` | list[dict] | Por página: `page`, `text`, `num_words` | `[{"page": 1, "text": "...", "num_words": 53}]` |
| `metodo` | str | `nativo` u `ocr` | `nativo` |
| `tablas` | list[dict] | Presente si hay tablas; cada una con `data` (matriz), `page`, `accuracy` | `[{"data": [["Concepto", ...]], "page": 1, "accuracy": 99.5}]` |
| `num_tablas` | int | Cantidad de tablas detectadas (si hay) | `1` |
| `tiempo_procesamiento` | float | Segundos de procesamiento | `0.18` |
| `ocr_error` | bool | Solo si el OCR falló | `true` |
| `kpis_anterior` | list[dict] | Opcional, KPIs del periodo previo para variaciones | `[{"nombre_kpi": "...", "valor": 100}]` |

## 8. Archivos de ground truth

Los archivos de validación en `documentation/ground_truth/` usan una **estructura normalizada** distinta a la nativa para facilitar la revisión manual:

| Clave | Tipo | Correspondencia con nativa |
| --- | --- | --- |
| `tables[].headers` | list[str] | `tablas[0].data[0]` |
| `tables[].rows` | list[list[str]] | `tablas[0].data[1:]` |
| `texto_completo` | str | `texto_completo` (idéntico) |
| `metadata.num_paginas` | int | `num_paginas` |

Los archivos `documentation/ground_truth/resumenes_esperados/*.json` son los que consume `training/validar.py` y contienen:

| Clave | Tipo | Descripción | Ejemplo |
| --- | --- | --- | --- |
| `archivo` | str | Nombre del archivo de predicción a validar | `"reporte_enero_2026.json"` |
| `campos` | dict[str, value] | Campos extraídos de referencia (texto, numéricos, booleanos) | `{"palabras_texto": 53}` |
| `kpis` | dict[str, float] | Valores de referencia por KPI (tolerancia 5%) | `{"total": 4350000.0, "variacion": -390000.0}` |
| `resumen_narrativo` | str | Resumen de referencia esperado | `"El reporte de enero 2026 del Municipio Centro..."` |

## 9. Variables de entorno

Definidas en `app/config.py` (ver `DEPLOY.md` para detalles).

| Variable | Tipo | Default | Descripción |
| --- | --- | --- | --- |
| `DATABASE_URL` | str | `sqlite:///./resumen_reportes.db` | Cadena SQLAlchemy de la BD |
| `MLFLOW_TRACKING_URI` | str | `http://localhost:5000` | URI del servidor MLflow |
| `OPENAI_API_KEY` | str | `""` | Llave de OpenAI (vacía ⇒ modo mock) |
| `OPENAI_MODEL` | str | `gpt-4o-mini` | Modelo LLM para resúmenes |
| `OCR_ENGINE` | str | `tesseract` | Motor OCR de respaldo |
| `MODELO_NOMBRE` | str | `resumen-plantilla` | Nombre del modelo registrado en MLflow |
| `MODELO_STAGE` | str | `latest` | Stage del modelo en MLflow |
| `MAX_PDF_SIZE_MB` | int | `50` | Tamaño máximo del PDF (MB) |