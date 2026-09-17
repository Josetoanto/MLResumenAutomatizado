# Documentación de la API

> **Base URL (local):** `http://localhost:8000`
> **Servicio:** ResumenAutomatizado-Reportes — extracción de datos de reportes PDF y generación de resúmenes ejecutivos.
> **Esquema OpenAPI interactivo:** `http://localhost:8000/docs` (Swagger UI) y `http://localhost:8000/openapi.json`.

## Autenticación

En producción (`API_KEYS` configurada en el entorno) los routers **`/reportes`,
`/resumenes`, `/kpis` e `/ia`** exigen el header:

```
X-API-Key: <clave>
```

Rutas públicas (sin clave): `/`, `/health`, `/docs`, `/redoc`, `/openapi.json`.
Sin clave válida la API responde `401`. Swagger UI incluye el botón **Authorize**
para ingresar la clave. Cuando `API_KEYS` está vacía (desarrollo/CI) la
autenticación queda desactivada y no hay restricción.

Los ejemplos de `curl` de este documento incluyen `-H "X-API-Key: <clave>"` de
forma opcional; quítalo sólo cuando la API esté protegida.

## Endpoints

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/` | Salud básica del servicio |
| `GET` | `/health` | Estado del servicio y de la base de datos |
| `POST` | `/reportes` | Carga un reporte PDF y extrae sus datos |
| `POST` | `/reportes/lote` | Carga varios PDFs en lote |
| `POST` | `/reportes/{reporte_id}/reprocesar` | Re-ejecuta la extracción de un reporte almacenado |
| `POST` | `/reportes/{reporte_id}/aprobacion` | Cambia el estado de aprobación de un reporte |
| `GET` | `/reportes` | Lista los reportes registrados |
| `GET` | `/reportes/{reporte_id}` | Obtiene un reporte por ID |
| `GET` | `/reportes/{reporte_id}/extraccion` | Obtiene la extracción de un reporte |
| `POST` | `/resumenes/generar` | Genera un resumen para un rango de periodos |
| `GET` | `/resumenes` | Lista los resúmenes generados |
| `GET` | `/resumenes/{resumen_id}` | Obtiene un resumen por ID |
| `GET` | `/resumenes/{resumen_id}/comparar` | Compara el periodo del resumen con otro |
| `GET` | `/kpis` | Lista KPIs (filtros `periodo`, `nombre_kpi`) |
| `GET` | `/kpis/tendencia` | Serie temporal de un KPI |
| `POST` | `/ia/maestros` | Registra un documento maestro (PDF o `.txt`) |
| `POST` | `/ia/maestros/texto` | Registra un documento maestro desde texto |
| `GET` | `/ia/maestros` | Lista documentos maestros |
| `GET` | `/ia/maestros/{maestro_id}` | Detalle de un documento maestro |
| `POST` | `/ia/mejorar` | IA propone versión mejorada de un informe de área |
| `POST` | `/ia/evaluar` | Evalúa un informe contra el documento maestro |
| `POST` | `/ia/consolidar` | Consolida informes aprobados (cuatrimestral/anual) |
| `GET` | `/ia/propuestas` | Lista propuestas de IA |
| `GET` | `/ia/propuestas/{propuesta_id}` | Detalle de una propuesta |
| `POST` | `/ia/propuestas/{propuesta_id}/aprobar` | Aprobación humana de una propuesta |
| `POST` | `/ia/propuestas/{propuesta_id}/rechazar` | Rechazo humano de una propuesta |
| `GET` | `/ia/evaluaciones` | Lista evaluaciones maestro–estudiante |
| `GET` | `/ia/evaluaciones/{evaluacion_id}` | Detalle de una evaluación |

---

## 1. `GET /health`

Devuelve el estado del servicio, la base de datos y el modelo MLflow activo.

```bash
curl -s http://localhost:8000/health | python3 -m json.tool
```

```json
{
  "status": "ok",
  "service": "resumen-automatizado-reportes",
  "database": "ok",
  "modelo": "resumen-plantilla",
  "stage": "latest"
}
```

| Código | Condición |
| --- | --- |
| `200` | Respuesta correcta (`database` puede ser `ok` o `error`). |

---

## 2. `POST /reportes`

Carga un PDF, deduplica por hash, extrae texto/tablas y calcula KPIs.

```bash
curl -s -X POST http://localhost:8000/reportes \
  -F "file=@documentation/reportes_ejemplo/reporte_enero_2026.pdf" \
  | python3 -m json.tool
```

```json
{
  "reporte_id": 1,
  "nombre_archivo": "reporte_enero_2026.pdf",
  "periodo": "2026-01",
  "estado_procesamiento": "completado"
}
```

Errores:

| Código | Caso |
| --- | --- |
| `400` | El archivo no es PDF o excede `MAX_PDF_SIZE_MB` / PDF corrupto |
| `409` | El PDF ya fue procesado (mismo SHA-256) |
| `500` | Error interno durante la extracción |

Ejemplo de `409`:

```json
{
  "detail": "El PDF ya fue procesado (reporte_id=1)"
}
```

---

## 3. `POST /reportes/{reporte_id}/reprocesar`

Re-ejecuta la extracción sobre el PDF almacenado del reporte y reemplaza la
extracción y los KPIs vigentes. Es la vía de recuperación cuando un reporte
quedó en estado `error` o cuando se quiere evaluar el pipeline actual sin
volver a subir el archivo.

```bash
curl -s -X POST http://localhost:8000/reportes/1/reprocesar \
  | python3 -m json.tool
```

```json
{
  "reporte_id": 1,
  "estado_procesamiento": "completado",
  "confianza_ocr": 0.9
}
```

| Código | Caso |
| --- | --- |
| `404` | Reporte inexistente o PDF almacenado eliminado |
| `500` | Error durante la extracción |

---

## 4. `POST /reportes/lote`

Procesa múltiples PDFs. Los duplicados se omiten; los errores individuales no
rompen el lote y se reportan por archivo en la respuesta.

```bash
curl -s -X POST http://localhost:8000/reportes/lote \
  -F "files=@documentation/reportes_ejemplo/reporte_enero_2026.pdf" \
  -F "files=@documentation/reportes_ejemplo/reporte_febrero_2026.pdf" \
  -F "files=@documentation/reportes_ejemplo/reporte_marzo_2026.pdf" \
  | python3 -m json.tool
```

```json
{
  "procesados": 2,
  "reportes": [2, 3],
  "errores": [
    {
      "archivo": "reporte_corrupto.pdf",
      "error": "PDF inválido o corrupto: no se pudo leer el documento"
    }
  ]
}
```

---

## 5. `GET /reportes`

Lista los reportes con paginación `skip`/`limit` (defaults `0`/`100`).

```bash
curl -s "http://localhost:8000/reportes?skip=0&limit=10" | python3 -m json.tool
```

```json
[
  {
    "id": 1,
    "nombre_archivo": "reporte_enero_2026.pdf",
    "fecha_reporte": "2026-01-15",
    "periodo": "2026-01",
    "municipio_area": "Reporte",
    "hash_archivo": "a3f5d2b1e629c1d1e71650c3f6e92b25614a7f6de3a5d4f66dc9e0a3b5f2c8d0",
    "estado_procesamiento": "completado",
    "creado_en": "2026-01-15T10:31:02.123456"
  }
]
```

---

## 6. `GET /reportes/{reporte_id}`

```bash
curl -s http://localhost:8000/reportes/1 | python3 -m json.tool
```

```json
{
  "id": 1,
  "nombre_archivo": "reporte_enero_2026.pdf",
  "fecha_reporte": "2026-01-15",
  "periodo": "2026-01",
  "municipio_area": "Reporte",
  "hash_archivo": "a3f5d2b1...",
  "estado_procesamiento": "completado",
  "creado_en": "2026-01-15T10:31:02.123456"
}
```

| Código | Caso |
| --- | --- |
| `404` | `{"detail": "Reporte no encontrado"}` |

---

## 7. `GET /reportes/{reporte_id}/extraccion`

Devuelve la extracción completa (texto, páginas, tablas, confianza, tiempo).

```bash
curl -s http://localhost:8000/reportes/1/extraccion | python3 -m json.tool
```

```json
{
  "id": 1,
  "reporte_id": 1,
  "datos_extraidos": {
    "metadata": {
      "titulo": "Reporte de Ingresos Municipales - Enero 2026 - Municipio Centro",
      "autor": "Direccion de Finanzas - Municipio Centro",
      "materia": "Ingresos Municipales Enero 2026",
      "palabras_clave": null,
      "num_paginas": 1,
      "fecha_creacion": "D:20260115103000+00'00'"
    },
    "num_paginas": 1,
    "texto_completo": "Reporte de Ingresos Municipales - Enero 2026 - Municipio Centro\\n...",
    "paginas": [
      {"page": 1, "text": "...", "num_words": 53, "metodo": "nativo"}
    ],
    "metodo": "nativo",
    "paginas_ocr": 0,
    "paginas_nativas": 1,
    "num_paginas_documento": 1,
    "tablas": [
      {
        "data": [
          ["Concepto", "Presupuesto", "Ejecutado", "Pct"],
          ["Educación", "1,250,000", "1,180,000", "94%"],
          ["Salud", "980,000", "940,000", "96%"]
        ],
        "page": 1,
        "accuracy": 99.5,
        "origen": "camelot_lattice"
      }
    ],
    "num_tablas": 1,
    "tiempo_procesamiento": 0.18
  },
  "confianza_ocr": 0.9,
  "tiempo_procesamiento": 0.18
}
```

> **Extracción híbrida:** el extactor aplica OCR página por página solo donde el
> texto nativo es pobre (`metodo` puede ser `nativo`, `ocr` o `mixto`). La
> detección de tablas usa el motor configurado (camelot `lattice` → `stream`)
> con **pdfplumber como respaldo** cuando camelot no está instalado o falla, por
> lo que las tablas se extraen incluso sin Ghostscript. Los fallos de OCR o
> tablas se marcan con las claves `ocr_error` / `tabla_error` y se registran en
> logs, en lugar de tragarse en silencio.

---

## 8. `POST /resumenes/generar`

Genera un resumen narrativo consolidando reportes y KPIs en `[periodo_inicio, periodo_fin]`.

```bash
curl -s -X POST http://localhost:8000/resumenes/generar \
  -H "Content-Type: application/json" \
  -d '{"periodo_inicio": "2026-01", "periodo_fin": "2026-03"}' \
  | python3 -m json.tool
```

```json
{
  "id": 1,
  "periodo_inicio": "2026-01",
  "periodo_fin": "2026-03",
  "reportes_incluidos": [1, 2, 3],
  "kpis_consolidados": {
    "total_Presupuesto": {"valor": "13460000.00", "unidad": "unidades"},
    "total_Ejecutado": {"valor": "12839000.00", "unidad": "unidades"},
    "promedio_Pct": {"valor": "95.47", "unidad": "%"}
  },
  "texto_narrativo": "## Resumen General ...",
  "modelo_llm_usado": "gpt-4o-mini",
  "creado_en": "2026-04-01T09:00:00.123456"
}
```

| Código | Caso |
| --- | --- |
| `400` | `{"detail": "No hay KPIs en el rango 2026-01..2026-03"}` |
| `500` | Error del LLM o de persistencia |

---

## 9. `GET /resumenes`

```bash
curl -s "http://localhost:8000/resumenes?limit=5" | python3 -m json.tool
```

Devuelve una lista de `ResumenResponse` (misma estructura que el `201` anterior).

---

## 10. `GET /resumenes/{resumen_id}`

```bash
curl -s http://localhost:8000/resumenes/1 | python3 -m json.tool
```

| Código | Caso |
| --- | --- |
| `404` | `{"detail": "Resumen no encontrado"}` |

---

## 11. `GET /resumenes/{resumen_id}/comparar`

Compara el periodo actual del resumen contra el `periodo_anterior` dado.

```bash
curl -s "http://localhost:8000/resumenes/1/comparar?periodo_anterior=2025-12" \
  | python3 -m json.tool
```

```json
{
  "periodo_anterior": "2025-12",
  "periodo_actual": "2026-01",
  "kpis_anterior": [
    {"nombre_kpi": "total_Presupuesto", "valor": 4100000.0, "unidad": "unidades", "periodo": "2025-12"}
  ],
  "kpis_actual": [
    {"nombre_kpi": "total_Presupuesto", "valor": 4350000.0, "unidad": "unidades", "periodo": "2026-01"}
  ],
  "variaciones": {
    "total_Presupuesto": 6.1
  },
  "narrativa": "## Análisis comparativo ..."
}
```

| Código | Caso |
| --- | --- |
| `400` | Faltan KPIs en alguno de los periodos |
| `404` | Resumen no encontrado |

---

## 12. `GET /kpis`

Filtros opcionales: `periodo` y `nombre_kpi`.

```bash
curl -s "http://localhost:8000/kpis?periodo=2026-01&nombre_kpi=total_Presupuesto" \
  | python3 -m json.tool
```

```json
{
  "kpis": [
    {
      "id": 1,
      "reporte_id": 1,
      "nombre_kpi": "total_Presupuesto",
      "valor": 4350000.0,
      "unidad": "unidades",
      "periodo": "2026-01",
      "calculado_en": "2026-01-15T10:31:05.123456"
    }
  ],
  "total": 1
}
```

---

## 13. `GET /kpis/tendencia`

Serie temporal de un KPI en los últimos `periodos` (default `3`).

```bash
curl -s "http://localhost:8000/kpis/tendencia?nombre=total_Ejecutado&periodos=3" \
  | python3 -m json.tool
```

```json
[
  {
    "id": 2,
    "reporte_id": 1,
    "nombre_kpi": "total_Ejecutado",
    "valor": 4140000.0,
    "unidad": "unidades",
    "periodo": "2026-01",
    "calculado_en": "2026-01-15T10:31:05.123456"
  }
]
```

| Código | Caso |
| --- | --- |
| `404` | `{"detail": "No hay KPIs para 'total_Ejecutado'"}` |

---

## 14. `GET /`

```bash
curl -s http://localhost:8000/
```

```json
{
  "status": "ok",
  "service": "ResumenAutomatizado-Reportes"
}
```

---

## Flujo de integración recomendado

```bash
# 1) Salud del servicio
curl -s http://localhost:8000/health

# 2) Cargar los reportes del trimestre
for f in documentation/reportes_ejemplo/*.pdf; do
  curl -s -X POST http://localhost:8000/reportes -F "file=@$f"
done

# 3) Ver los KPIs del trimestre
curl -s "http://localhost:8000/kpis?periodo=2026-01"

# 4) Generar resumen del trimestre
curl -s -X POST http://localhost:8000/resumenes/generar \
  -H "Content-Type: application/json" \
  -d '{"periodo_inicio": "2026-01", "periodo_fin": "2026-03"}'
```

## Referencias de código

- Routers: `app/infrastructure/api/routers/{health,reportes,resumenes,kpis,informes_ia}.py`
- Esquemas: `app/infrastructure/api/schemas.py`
- Aplicación: `app/main.py`
- Códigos descriptivos de error en `app/application/cargar_reporte.py` (`RegistroDuplicadoError`).

---

# Anexo — Módulo de IA para informes POA

> Los endpoints bajo `/ia` generan **propuestas preliminares**. La aprobación
> final la realiza el equipo planificador con `POST /ia/propuestas/{id}/aprobar|rechazar`
> o `POST /reportes/{id}/aprobacion`. Sin `OPENAI_API_KEY` el asistente opera en
> **modo mock determinista**.

## A.1 `POST /ia/maestros` — registrar un documento maestro (archivo)

`multipart/form-data`. Acepta PDF o texto plano (`.txt`); de un PDF se extrae
`texto_completo` con el pipeline normal.

```bash
curl -s -X POST http://localhost:8000/ia/maestros \
  -F "file=@maestro_2024.pdf" \
  -F "nombre=maestro-2024" \
  -F "tipo_informe=anual" \
  -F 'secciones_esperadas=["Contexto","Avances","Indicadores"]' \
  | python3 -m json.tool
```

| Código | Caso |
| --- | --- |
| `201` | Maestro creado |
| `400` | Extensión no soportada o sin texto útil |

## A.2 `POST /ia/maestros/texto` — registrar un documento maestro (JSON)

```json
{
  "nombre": "maestro-2024",
  "tipo_informe": "anual",
  "periodo_origen": "2024",
  "contenido_texto": "Informe institucional de referencia...",
  "secciones_esperadas": ["Contexto", "Avances", "Indicadores"]
}
```

## A.3 `POST /ia/mejorar` — propuesta de mejora de un informe de área

Requiere un reporte `completado` con texto extraído. Devuelve una
`PropuestaIA` en estado `propuesta`.

```bash
curl -s -X POST http://localhost:8000/ia/mejorar \
  -H "Content-Type: application/json" -d '{"reporte_id": 1}'
```

```json
{
  "id": 1,
  "reporte_id": 1,
  "tipo": "mejora_informe",
  "estado": "propuesta",
  "texto_original": "Contexto: ...",
  "texto_propuesto": "# Informe POA del área ...",
  "cambios": [
    {"tipo": "estructura", "descripcion": "..."},
    {"tipo": "redaccion", "descripcion": "..."}
  ],
  "modelo_llm_usado": "gpt-4o-mini"
}
```

| Código | Caso |
| --- | --- |
| `404` | Reporte inexistente |
| `400` | Reporte no procesado o sin texto extraído |
| `201` | Propuesta generada |

## A.4 `POST /ia/evaluar` — evaluación maestro–estudiante

```bash
curl -s -X POST http://localhost:8000/ia/evaluar \
  -H "Content-Type: application/json" \
  -d '{"reporte_id": 1, "documento_maestro_id": 1}'
```

```json
{
  "reporte_id": 1,
  "documento_maestro_id": 1,
  "puntaje_estructura": 100.0,
  "puntaje_redaccion": 88.0,
  "puntaje_coherencia": 94.0,
  "puntaje_global": 95.2,
  "secciones_esperadas": ["Contexto", "Avances"],
  "secciones_presentes": ["Contexto", "Avances"],
  "secciones_omitidas": [],
  "secciones_extra": [],
  "parrafos_inconsistentes": [],
  "veredicto": "aprobar",
  "resumen_analisis": "Buen cumplimiento (modo mock)"
}
```

Veredicto: `aprobar` ≥ 80 · `corregir` ≥ 50 · `rechazar` < 50 (sobre `puntaje_global`).

## A.5 `POST /ia/consolidar` — consolidación institucional

Solo consolida reportes con `estado_aprobacion == aprobado`.

```bash
curl -s -X POST http://localhost:8000/ia/consolidar \
  -H "Content-Type: application/json" \
  -d '{"periodo_inicio": "2026-01", "periodo_fin": "2026-03", "tipo": "cuatrimestral"}'
```

| Código | Caso |
| --- | --- |
| `400` | `tipo` no es `cuatrimestral`/`anual`, o no hay reportes aprobados en el rango |
| `201` | Propuesta de consolidación generada |

## A.6 Aprobación humana

```bash
# Aprobar una propuesta (con edición opcional y revisor)
curl -s -X POST http://localhost:8000/ia/propuestas/1/aprobar \
  -H "Content-Type: application/json" \
  -d '{"texto_editado": "Versión final revisada", "usuario_revisor": "ana.plan"}'

# Rechazar una propuesta (obligatorio motivo)
curl -s -X POST http://localhost:8000/ia/propuestas/1/rechazar \
  -H "Content-Type: application/json" \
  -d '{"motivo": "Faltan indicadores de impacto", "usuario_revisor": "ana.plan"}'

# Fijar manualmente el estado de aprobación de un reporte
curl -s -X POST http://localhost:8000/reportes/1/aprobacion \
  -H "Content-Type: application/json" -d '{"estado": "en_revision"}'
```

Estados de aprobación válidos de `Reporte`: `borrador`, `en_revision`,
`aprobado`, `rechazado`.

## A.7 Consultas

- `GET /ia/maestros` · `GET /ia/maestros/{id}`
- `GET /ia/propuestas` · `GET /ia/propuestas/{id}`
- `GET /ia/evaluaciones` · `GET /ia/evaluaciones/{id}`