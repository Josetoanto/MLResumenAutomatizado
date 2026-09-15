# Especificación de Dominio

> **Proyecto:** ResumenAutomatizado-Reportes
> **Objetivo del documento:** Definir el vocabulario del dominio, las entidades, los casos de uso y las reglas de negocio del sistema que automatiza la extracción de datos de reportes PDF y la generación de resúmenes ejecutivos.

## 1. Propósito del sistema

El sistema recibe **reportes en PDF** (por ejemplo, reportes de ingresos municipales mensuales), extrae de forma automática el texto y las **tablas** contenidas, calcula **KPIs** a partir de los datos numéricos y genera **resúmenes ejecutivos** en lenguaje natural mediante un modelo LLM. Los resúmenes pueden cubrir un rango de periodos (p. ej. `2026-01` a `2026-03`) y comparar dos periodos entre sí.

La arquitectura sigue un **estilo hexagonal (puertos y adaptadores)**: el núcleo de dominio y los casos de uso no dependen de FastAPI, de la base de datos ni del proveedor de LLM.

## 2. Glosario del dominio

| Término | Definición |
| --- | --- |
| **Reporte** | Documento PDF institucional subido al sistema para su análisis. |
| **Plantilla** | Descripción declarativa del formato esperado de un tipo de reporte (columnas, patrones regex). |
| **Extracción** | Resultado del procesamiento de un PDF: texto completo, páginas, tablas detectadas y metadatos. |
| **KPI** | Métrica derivada de la extracción (totales, promedios, variaciones). |
| **Resumen** | Narrativa ejecutiva en lenguaje natural generada a partir de KPIs y datos extraídos. |
| **Periodo** | Identificador mensual en formato `YYYY-MM` que clasifica un reporte. |
| **Hash de archivo** | Huella SHA-256 del PDF usada para detectar cargas duplicadas. |
| **Documento maestro** | Informe de referencia de años anteriores (PDF o texto) usado como "maestro" en la evaluación de informes de área. |
| **Propuesta IA** | Versión preliminar generada por la IA (mejora de informe o consolidación institucional) que requiere aprobación humana. |
| **Evaluación maestro–estudiante** | Comparación de un informe de área ("estudiante") contra el documento maestro para detectar cumplimiento de estructura, calidad de redacción y párrafos inconsistentes. |
| **Estado de aprobación** | Etapa humana de un reporte o propuesta: `borrador`, `en_revision`, `aprobado` o `rechazado`. |

## 3. Entidades

### 3.1 Reporte

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único generado por la base de datos. |
| `nombre_archivo` | str | Nombre original del PDF cargado. |
| `fecha_reporte` | date | Fecha del reporte, derivada del `creationDate` del PDF (o la fecha actual si no existe). |
| `periodo` | str | Clasificación mensual `YYYY-MM` calculada con `get_periodo_from_date`. |
| `municipio_area` | str | Primer token del texto extraído (p. ej. `Centro`), usado como índice de municipio. |
| `hash_archivo` | str | SHA-256 del contenido del PDF. |
| `estado_procesamiento` | str | `pendiente`, `procesando`, `completado` o `error: <detalle>`. |
| `estado_aprobacion` | str | Aprobación humana: `borrador`, `en_revision`, `aprobado` o `rechazado`. Default `borrador`. |
| `creado_en` | datetime | Marca de tiempo de creación del registro. |

### 3.2 Plantilla

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `nombre` | str | Nombre de la plantilla (p. ej. `Reporte Municipal Mensual`). |
| `columnas_esperadas` | list[str] | Columnas que debe contener la tabla del reporte. |
| `patrones_regex` | dict[str, str] | Patrones regex por campo para validar/clasificar una extracción. |
| `ejemplo_pdf` | str | Ruta opcional a un PDF de ejemplo. |
| `version` | int | Versión de la plantilla (default 1). |

### 3.3 Extracción

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `reporte_id` | int | Referencia al reporte procesado. |
| `datos_extraidos` | dict | Estructura con `texto_completo`, `paginas`, `metadata`, `num_paginas`, `metodo` y opcionalmente `tablas`/`num_tablas`. |
| `confianza_ocr` | float | Confianza (0-1) del método de extracción; 0.9 para texto nativo. |
| `tiempo_procesamiento` | float | Segundos que tomó la extracción. |

La estructura interna de `datos_extraidos` generada por el `ExtractorRegular` es:

```json
{
  "metadata": {"titulo": "...", "autor": "...", "num_paginas": 1, "fecha_creacion": "..."},
  "num_paginas": 1,
  "texto_completo": "Reporte de Ingresos Municipales - Enero 2026 ...",
  "paginas": [{"page": 1, "text": "...", "num_words": 53}],
  "metodo": "nativo",
  "tablas": [{"data": [["Concepto", "Presupuesto", ...], ["Educación", "1,250,000", ...]], "page": 1, "accuracy": 99.5}],
  "num_tablas": 1,
  "tiempo_procesamiento": 0.18
}
```

### 3.4 KPI

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `reporte_id` | int | Reporte del cual se derivó el KPI. |
| `nombre_kpi` | str | Nombre normalizado, p. ej. `total_Presupuesto`, `promedio_Ejecutado`, `variacion_Ingresos`. |
| `valor` | float | Valor numérico con 2 decimales. |
| `unidad` | str | `unidades` o `%`, según la métrica. |
| `periodo` | str | Periodo `YYYY-MM` del reporte fuente. |
| `calculado_en` | datetime | Marca de tiempo del cálculo. |

### 3.5 Resumen

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `periodo_inicio` | str | Límite inferior del rango (`YYYY-MM`). |
| `periodo_fin` | str | Límite superior del rango (`YYYY-MM`). |
| `reportes_incluidos` | list[int] | IDs de los reportes cubiertos. |
| `kpis_consolidados` | dict | KPIs agregados en el rango, `{nombre: {valor, unidad}}`. |
| `texto_narrativo` | str | Resumen en Markdown generado por el LLM. |
| `modelo_llm_usado` | str | Identificador del modelo (p. ej. `gpt-4o-mini`). |
| `creado_en` | datetime | Marca de tiempo de generación. |

### 3.6 DocumentoMaestro

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `nombre` | str | Nombre identificador (p. ej. `maestro-2024`). |
| `tipo_informe` | str | Tipo de informe maestro: `institucional`, `anual`, etc. |
| `periodo_origen` | str | Periodo del que proviene el maestro (p. ej. `2024`). |
| `contenido_texto` | str | Texto completo del documento maestro. |
| `secciones_esperadas` | list[str] | Secciones que todo informe de área debe contener. |
| `activo` | bool | Indica si el maestro es el vigente (default `true`). |
| `creado_en` | datetime | Marca de tiempo de registro. |

### 3.7 PropuestaIA

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `reporte_id` | int \| None | Reporte de área asociado (solo `mejora_informe`). |
| `tipo` | str | `mejora_informe` o `consolidacion_institucional`. |
| `periodo_inicio` / `periodo_fin` | str \| None | Rango cubierto (solo consolidación). |
| `reportes_incluidos` | list[int] | IDs de los reportes aprobados agrupados (solo consolidación). |
| `texto_original` | str | Texto de origen (informe del área). |
| `texto_propuesto` | str | Borrador preliminar generado por la IA. |
| `cambios` | list[dict] | Cambios propuestos (estructura/redacción) en `mejora_informe`. |
| `estado` | str | `propuesta`, `en_revision`, `aprobado` o `rechazado`. |
| `texto_editado_humano` | str \| None | Texto final editado/revisado por el equipo planificador. |
| `motivo_rechazo` | str \| None | Razón del rechazo humano. |
| `usuario_revisor` | str \| None | Persona que aprobó/rechazó. |
| `modelo_llm_usado` | str | Modelo que generó el borrador. |
| `creado_en` / `aprobado_en` | datetime | Marcas de tiempo. |

### 3.8 EvaluacionInforme

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `id` | int | Identificador único. |
| `reporte_id` | int | Informe de área evaluado ("estudiante"). |
| `documento_maestro_id` | int | Documento maestro de referencia. |
| `puntaje_estructura` / `puntaje_redaccion` / `puntaje_coherencia` | float | Métricas 0-100. |
| `puntaje_global` | float | `0.5·estructura + 0.3·redacción + 0.2·coherencia`. |
| `secciones_esperadas` / `presentes` / `omitidas` / `extra` | list[str] | Cumplimiento de estructura. |
| `parrafos_inconsistentes` | list[dict] | `{parrafo, razon}` detectados. |
| `veredicto` | str | `aprobar` (≥80), `corregir` (≥50) o `rechazar` (<50). |
| `resumen_analisis` | str | Comentario breve del evaluador. |
| `modelo_llm_usado` | str | Modelo evaluador. |
| `creado_en` | datetime | Marca de tiempo. |

## 4. Casos de uso

### 4.1 CU-01: Registrar un reporte (CargarReporte)

1. El usuario hace `POST /reportes` con un archivo PDF.
2. El sistema valida: extensión `.pdf`, legibilidad del PDF y tamaño <= `MAX_PDF_SIZE_MB`.
3. Se calcula el hash SHA-256; si ya existe un reporte con ese hash, se rechaza con **409 Conflicto** (`RegistroDuplicadoError`).
4. Se deriva `fecha_reporte` (desde `creationDate`), `periodo` (`YYYY-MM`) y `municipio_area` (primer token del texto).
5. Se guarda el reporte en estado `procesando`, se ejecuta la extracción y se guarda la extracción con su confianza.
6. El estado final del reporte pasa a `completado`.
7. Si el endpoint lo enlaza, los KPIs del reporte se calculan y persisten.

### 4.2 CU-02: Procesar un lote de reportes (ProcesarLote)

1. El usuario hace `POST /reportes/lote` con múltiples PDFs.
2. Los archivos se deduplican por hash contra los reportes ya registrados.
3. Cada PDF no duplicado se procesa con `CargarReporte`; los errores individuales no abortan el lote.

### 4.3 CU-03: Generar un resumen de rango (GenerarResumen)

1. `POST /resumenes/generar` con `periodo_inicio` y `periodo_fin`.
2. El sistema agrupa los reportes cuyo `periodo` cae en `[inicio, fin]` y sus KPIs.
3. **Regla de negocio:** si no hay KPIs en el rango, la petición falla con **400**.
4. Los KPIs se agregan (suma para `unidades`, promedio aritmético para `%` y para nombres con prefijo `promedio_`).
5. El `ResumenLLM` genera la narrativa (mock determinista si no hay `OPENAI_API_KEY`).
6. El resumen se persiste y se devuelve.

### 4.4 CU-04: Comparar dos periodos (CompararPeriodos)

1. `GET /resumenes/{resumen_id}/comparar?periodo_anterior=YYYY-MM`.
2. Requiere KPIs en ambos periodos; en caso contrario responde **400**.
3. Calcula variaciones % por KPI y genera narrativa comparativa con `ResumenLLM.compare`.

### 4.5 CU-05: Calcular KPIs (calculate_kpis)

- A partir de `datos_extraidos` produce para cada columna numérica de tablas/series: `total_<columna>` y `promedio_<columna>`.
- Para series temporales planas agrega `variacion_<columna>`.
- Si existen `.kpis_anterior`, calcula `variacion_<nombre>` entre el periodo reciente y el previo.
- Añade `num_palabras_texto` a partir del texto completo.
- Los porcentajes se manejan en unidades `%` y se **agregan por promedio** (nunca por suma).

### 4.6 CU-06: Generar propuesta de mejora (MejorarInforme)

1. `POST /ia/mejorar` con el ID de un reporte de área procesado.
2. El sistema valida que el reporte exista y esté `completado`, y que tenga `texto_completo` extraído.
3. `AssistenteInformesLLM.mejorar_informe` propone una versión con mejor estructura y redacción conservando las cifras.
4. Se persiste una `PropuestaIA` en estado `propuesta`. **La IA nunca modifica el reporte original.**

### 4.7 CU-07: Evaluar un informe contra el maestro (EvaluarInformeMaestro)

1. `POST /ia/evaluar` con `reporte_id` y `documento_maestro_id`.
2. Se evalúa el texto del área contra el maestro y las `secciones_esperadas`.
3. El resultado es una `EvaluacionInforme` (puntajes 0-100, secciones, párrafos inconsistentes, veredicto).
4. El veredicto `aprobar` no equivale a la aprobación final: el equipo planificador decide con `GestionarPropuesta`/`CambiarEstadoAprobacion`.

### 4.8 CU-08: Consolidar informes institucionales (ConsolidarInstitucional)

1. `POST /ia/consolidar` con `periodo_inicio`, `periodo_fin` y `tipo` (`cuatrimestral`|`anual`).
2. **Regla de negocio:** solo se consolidan reportes con `estado_aprobacion == aprobado` y `estado_procesamiento == completado`. Si no hay ninguno, la petición falla con **400**.
3. Se agrupan sus textos y KPIs, y la IA genera la propuesta de informe institucional.
4. El resultado es una `PropuestaIA` de tipo `consolidacion_institucional` en estado `propuesta`.

### 4.9 CU-09: Aprobar/rechazar propuestas y estados de aprobación (GestionarPropuesta · CambiarEstadoAprobacion)

1. `POST /ia/propuestas/{id}/aprobar` (con `texto_editado` opcional y `usuario_revisor`): la propuesta pasa a `aprobado` y, si está ligada a un reporte, ese reporte pasa a `aprobado`.
2. `POST /ia/propuestas/{id}/rechazar` con `motivo`: la propuesta pasa a `rechazado` y su reporte asociado a `rechazado`.
3. `POST /reportes/{id}/aprobacion` permite al equipo planificador fijar manualmente cualquier estado válido de un reporte.

## 5. Reglas de negocio

1. **R1 – Deduplicación:** dos PDFs con el mismo contenido SHA-256 son el mismo reporte; la segunda carga se rechaza con 409.
2. **R2 – Formato de periodo:** todo periodo es `YYYY-MM` (`parse_periodo` valida año/mes en `1..12`).
3. **R3 – Control de tamaño:** `MAX_PDF_SIZE_MB` (default 50 MB) limita el PDF aceptado.
4. **R4 – Extensiones:** solo se aceptan archivos con extensión `.pdf` (400 en caso contrario).
5. **R5 – Requisito de KPIs:** no se genera resumen ni comparación sin KPIs en los periodos consultados.
6. **R6 – Agregación de KPIs:** los KPIs en `unidades` se suman; los `%` y los `promedio_*` se promedian.
7. **R7 – Confianza de extracción:** texto nativo => 0.9; OCR => `min(0.9, 0.3 + palabras_por_pagina/300)`; fallo de OCR => 0.35.
8. **R8 – Mínimos de tabla:** una tabla se considera válida si tiene al menos 2 filas y 2 columnas (`MIN_ROWS`, `MIN_COLS`).
9. **R9 – Municipio:** `municipio_area` se toma del primer token del texto extraído; si no hay texto, `desconocido`.
10. **R10 – Modo mock:** sin `OPENAI_API_KEY` el generador devuelve una respuesta determinista marcada como mock, permitiendo desarrollo y pruebas.
11. **R11 – Control humano de la IA:** la IA solo genera propuestas preliminares (`propuesta`); la aprobación final (`aprobado`) la realiza una persona. Aprobar/rechazar una propuesta literalmente ligada a un reporte actualiza el `estado_aprobacion` del reporte.
12. **R12 – Consolidación condicional:** la consolidación institucional solo incluye reportes aprobados por humanos.
13. **R13 – Umbrales de veredicto:** `aprobar` ≥ 80, `corregir` ≥ 50, `rechazar` < 50 sobre `puntaje_global`.
14. **R14 – Estados de aprobación válidos:** `borrador`, `en_revision`, `aprobado` y `rechazado`; cualquier otro valor se rechaza con 400.

## 6. Arquitectura hexagonal

### 6.1 Mapa de módulos

```
┌────────────────────────────────────────────────────────────────────────────┐
│                            app (paquete raíz)                              │
│                                                                            │
│  ┌──────────────┐    ┌─────────────────────┐    ┌────────────────────────┐ │
│  │   domain     │    │    application      │    │    infrastructure      │ │
│  │  (núcleo)    │    │   (casos de uso)    │    │      (adaptadores)     │ │
│  │              │    │                     │    │                        │ │
│  │  entities.py │───▶│  cargar_reporte.py  │───▶│  api/        routers   │ │
│  │  ports.py    │    │  procesar_lote.py   │    │  db/         models    │ │
│  │              │    │  generar_resumen.py │    │             repos      │ │
│  │              │    │  comparar_periodos.py│   │  extraction/ extractor │ │
│  │              │    │  buckets.py         │    │             pdf_parser │ │
│  │              │    │  informes_ia.py     │    │             tabla_det. │ │
│  │              │    │  reprocesar_reporte │    │             ocr        │ │
│  │              │    │                     │    │  ml/         kpi_calc. │ │
│  │              │    │                     │    │             resumen_llm│ │
│  │              │    │                     │    │             assistente_llm │ │
│  │              │    │                     │    │             calidad    │ │
│  └──────────────┘    └─────────────────────┘    └────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────┘
```

### 6.2 Flujo de dependencia

```
   Entidades  (Reporte, Plantilla, Extraccion, KPI, Resumen, DocumentoMaestro,
               PropuestaIA, EvaluacionInforme)
        ▲
        │
   Puertos / Contratos   (IReporteRepo, IExtractor, IResumenGenerator,
                          IDocumentoMaestroRepo, IPropuestaRepo, IEvaluacionRepo,
                          IAssistenteInformes, ...)
        ▲
        │ implementan
   Casos de uso          (CargarReporte, ProcesarLote, GenerarResumen, MejorarInforme,
                          EvaluarInformeMaestro, ConsolidarInstitucional, ...)
        ▲
        │ invocan
   Adaptadores           (FastAPI, SQLModel/SQLAlchemy, PyMuPDF, camelot, OpenAI/httpx)
```

### 6.3 Puertos definidos en `app/domain/ports.py`

```
IReporteRepo      save · get_by_id · get_by_hash · list_by_periodo · list_all · count
IExtraccionRepo   save · get_by_reporte_id
IKPIRepo          save · save_bulk · get_by_periodo · get_tendencia
IResumenRepo      save · get_by_id · list_all
IPlantillaRepo    save · get_by_nombre · list_all
IExtractor        extract · extract_with_confidence
IResumenGenerator generate · compare
IDocumentoMaestroRepo save · get_by_id · get_activo · list_all
IPropuestaRepo    save · get_by_id · list_by_reporte · list_all
IEvaluacionRepo   save · get_by_id · list_by_reporte · list_all
IAssistenteInformes mejorar_informe · evaluar_contra_maestro · consolidar_institucional
```

### 6.4 Cómo se adapta cada capa externa

| Capa externa | Adaptador | Puertos que implementa |
| --- | --- | --- |
| PDF | `ExtractorRegular` (PyMuPDF + camelot + tesseract) | `IExtractor` |
| LLM | `ResumenLLM` (httpx/OpenAI) | `IResumenGenerator` |
| IA POA | `AssistenteInformesLLM` (httpx/OpenAI, mock determinista) | `IAssistenteInformes` |
| BD | `ReporteRepo`, `ExtraccionRepo`, `KPIRepo`, `ResumenRepo`, `DocumentoMaestroRepo`, `PropuestaRepo`, `EvaluacionRepo` | repositorios del dominio |
| HTTP | routers de FastAPI (`health`, `reportes`, `resumenes`, `kpis`, `informes_ia`) | — (exposición) |

## 7. Estructura de la base de datos

```
┌────────────────────────────┐    ┌────────────────────────────┐
│         reportes           │    │        plantillas          │
├────────────────────────────┤    ├────────────────────────────┤
│ id  PK                    │    │ id  PK                     │
│ nombre_archivo            │    │ nombre (idx)               │
│ fecha_reporte (datetime)  │    │ columnas_esperadas (JSON)  │
│ periodo (idx)             │    │ patrones_regex (JSON)      │
│ municipio_area            │    │ ejemplo_pdf                │
│ hash_archivo (idx)        │    │ version                    │
│ estado_procesamiento      │    └────────────────────────────┘
│ estado_aprobacion         │
│ creado_en                 │
└────────────────────────────┘
              │ 1
              │
              ▼ 0..1
┌────────────────────────────┐    ┌────────────────────────────┐
│        extracciones        │    │            kpis            │
├────────────────────────────┤    ├────────────────────────────┤
│ id PK                     │    │ id PK                     │
│ reporte_id (idx) FK       │    │ reporte_id (idx) FK       │
│ datos_extraidos (JSON)    │    │ nombre_kpi (idx)           │
│ confianza_ocr             │    │ valor                      │
│ tiempo_procesamiento      │    │ unidad                     │
└────────────────────────────┘    │ periodo (idx)             │
                                  │ calculado_en              │
                                  └────────────────────────────┘

┌────────────────────────────┐
│         resumenes          │
├────────────────────────────┤
│ id PK                     │
│ periodo_inicio            │
│ periodo_fin               │
│ reportes_incluidos (JSON) │
│ kpis_consolidados (JSON)  │
│ texto_narrativo           │
│ modelo_llm_usado          │
│ creado_en                 │
└────────────────────────────┘

┌────────────────────────────┐    ┌────────────────────────────┐
│      documento_maestros    │    │      propuestas_ia         │
├────────────────────────────┤    ├────────────────────────────┤
│ id PK                     │    │ id PK                     │
│ nombre (idx)              │    │ reporte_id (idx) NULL      │
│ tipo_informe              │    │ tipo (idx)                │
│ periodo_origen            │    │ periodo_inicio / _fin      │
│ contenido_texto           │    │ reportes_incluidos (JSON)  │
│ secciones_esperadas (JSON)│    │ texto_original            │
│ activo                    │    │ texto_propuesto           │
│ creado_en                 │    │ cambios (JSON)            │
└────────────────────────────┘    │ estado                   │
                                  │ texto_editado_humano     │
                                  │ motivo_rechazo           │
┌────────────────────────────┐    │ usuario_revisor          │
│     evaluaciones_informes  │    │ modelo_llm_usado         │
├────────────────────────────┤    │ creado_en / aprobado_en  │
│ id PK                     │    └────────────────────────────┘
│ reporte_id (idx)          │
│ documento_maestro_id      │
│ puntaje_estructura        │
│ puntaje_redaccion         │
│ puntaje_coherencia        │
│ puntaje_global            │
│ secciones_* (JSON)        │
│ parrafos_inconsistentes   │
│ veredicto                 │
│ resumen_analisis          │
│ modelo_llm_usado          │
│ creado_en                 │
└────────────────────────────┘
```

## 8. Referencias

- Código de dominio: `app/domain/entities.py`, `app/domain/ports.py`
- Casos de uso: `app/application/*.py` (incluye `informes_ia.py`)
- Adaptadores: `app/infrastructure/**` (incluye `ml/assistente_llm.py`, `api/routers/informes_ia.py`)
- Configuración del dominio: `app/config.py`, `config/02-config-extraction.yaml`
- Prompts de IA POA: `config/prompts/mejorar_informe.txt`, `evaluar_maestro_estudiante.txt`, `consolidar_institucional.txt`