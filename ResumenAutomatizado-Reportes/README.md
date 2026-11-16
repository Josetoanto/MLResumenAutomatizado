# ResumenAutomatizado-Reportes

API para **extraer datos de reportes PDF** (texto y tablas), **calcular KPIs** y
**generar resúmenes ejecutivos** con un modelo LLM. Construida con FastAPI en una
arquitectura hexagonal: el dominio y los casos de uso están desacoplados de la
infraestructura (BD, PDF, LLM).

## Características

- **Ingesta de PDFs** con deduplicación por hash SHA-256 (`POST /reportes`, `POST /reportes/lote`, `POST /reportes/{id}/reprocesar`).
- **Extracción híbrida por página**: texto nativo (PyMuPDF) con OCR de respaldo (Tesseract) solo donde falta, preprocesado configurable y lenguajes `spa+eng`.
- **Detección de tablas en cascada**: camelot (lattice → stream, opcional vía `requirements-train.txt`) con pdfplumber como respaldo automático.
- **Cálculo de KPIs** por columna: totales, promedios y variaciones porcentuales.
- **Resúmenes narrativos** por rango de periodos y **comparaciones** entre periodos mediante LLM (OpenAI), con modo mock sin API key.
- **Módulo de IA para informes POA**: mejora de informes de área, evaluación "maestro–estudiante" contra un documento de referencia y consolidación institucional (cuatrimestral/anual). La IA solo emite **propuestas preliminares**; el equipo planificador revisa, edita y aprueba.
- **Flujo de aprobación humana**: estados `borrador → en_revision → aprobado / rechazado` por reporte y por propuesta de IA.
- **Registro de experimentos** en MLflow y métricas de calidad (`quality_scorer`).

## Stack tecnológico

| Capa | Tecnología |
| --- | --- |
| API | FastAPI, uvicorn, Pydantic v2 |
| Dominio | Python, arquitectura hexagonal (puertos y adaptadores) |
| Persistencia | SQLModel / SQLAlchemy, PostgreSQL 16 (o SQLite en local) |
| Extracción | PyMuPDF, pdfplumber, pytesseract, Pillow (camelot-py opcional en `requirements-train.txt`) |
| ML / LLM | OpenAI API, pandas, NumPy (scikit-learn, MLflow en `requirements-train.txt`) |
| Infraestructura | Docker Compose |

## Estructura del proyecto

```
.
├── app/
│   ├── domain/               # entidades + puertos (hexagonal)
│   ├── application/          # casos de uso (CargarReporte, GenerarResumen, informes_ia, ...)
│   └── infrastructure/       # adaptadores: api, db, data, extraction, ml
├── config/
│   ├── 02-config-extraction.yaml
│   └── prompts/              # prompts de resumen y de IA POA
├── tests/                    # suite pytest
├── training/                 # entrenamiento y validación con MLflow (train.py, validar.py)
├── documentation/
│   ├── 01-especificacion-dominio.md
│   ├── 02-diccionario-datos.md
│   ├── 03-guia-plantillas.md
│   ├── api-documentacion.md
│   ├── DEPLOY.md
│   ├── openapi.json          # spec OpenAPI exportado
│   ├── scripts/              # generador de PDFs de ejemplo
│   ├── reportes_ejemplo/     # PDFs de ejemplo
│   └── ground_truth/         # ground truth de extracción y resúmenes
├── notebooks/                # EDA, OCR, validación de KPIs y evaluación
├── docker-compose.yml
├── Dockerfile
├── vercel.json
├── requirements.txt          # runtime de la API
├── requirements-train.txt    # MLflow, scikit-learn, camelot (Docker/entrenamiento)
└── requirements-analisis.txt # pandas/matplotlib/seaborn/jupyter (notebooks)
```

## Inicio rápido

### Docker (recomendado)

```bash
docker compose build
docker compose up -d
curl -s http://localhost:8000/health
```

### Local

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Sin `.env` la app usa SQLite (`resumen_reportes.db`) y el LLM en modo mock.
`.env.example` apunta a los servicios de Docker Compose (`db`, `mlflow`); cópialo
solo si levantas Postgres/MLflow por separado.

### Cargar los reportes de ejemplo

```bash
# Genera PDFs + ground truth
python documentation/scripts/generar_reportes_ejemplo.py

# Carga los tres reportes del trimestre
for f in documentation/reportes_ejemplo/*.pdf; do
  curl -s -X POST http://localhost:8000/reportes -F "file=@$f"
done

# Resumen ejecutivo enero-marzo 2026
curl -s -X POST http://localhost:8000/resumenes/generar \
  -H "Content-Type: application/json" \
  -d '{"periodo_inicio": "2026-01", "periodo_fin": "2026-03"}'
```

Docs interactivas: <http://localhost:8000/docs> · MLflow UI: <http://localhost:5000>

## Arquitectura hexagonal

```
        ┌──────────────────────── App ────────────────────────┐
        │                                                      │
FastAPI ▶│  application/  ─tools→  domain/ports  ◀─implem─  infrastructure/
        │  casos de uso            contratos                  │  adaptadores
        │  CargarReporte           IReporteRepo               │  api/ (routers)
        │  ProcesarLote            IExtractor                 │  db/ (sqlmodel)
        │  GenerarResumen          IResumenGenerator          │  extraction/ (pdf)
        │  CompararPeriodos        IPlantillaRepo             │  ml/ (llm, kpis)
        │  MejorarInforme          IDocumentoMaestroRepo      │
        │  EvaluarInformeMaestro   IPropuestaRepo             │
        │  ConsolidarInstitucional IEvaluacionRepo            │
        │  GestionarPropuesta      IAssistenteInformes        │
        │  CambiarEstadoAprobacion IReporteRepo               │
        └─────────────────────────────────────────────────────┘
                       Postgres      PDF file      OpenAI / mock
```

El flujo de datos por reporte es:

```
PDF ─▶ CargarReporte ─▶ Extracción (texto, páginas, tablas, metadata)
       ─▶ KPIs (totales / promedios / variaciones)
       ─▶ GenerarResumen ─▶ narrativa Markdown ─▶ GET /resumenes
```

### Módulo de IA para informes POA

Flujo de alto nivel (los resultados de la IA son SIEMPRE preliminares):

```
Documento maestro (PDF/.txt o texto) ─▶ POST /ia/maestros{,/texto}
Informe de área procesado ─▶ POST /ia/mejorar  ─▶ propuesta (borrador)
                          ─▶ POST /ia/evaluar  ─▶ evaluación vs. maestro
Propuestas ─▶ POST /ia/propuestas/{id}/aprobar|rechazar ─▶ reporte aprobado
Reportes aprobados ─▶ POST /ia/consolidar ─▶ propuesta institucional (cuatrimestral/anual)
Aprobación final ─▶ POST /ia/propuestas/{id}/aprobar  o  POST /reportes/{id}/aprobacion
```

## API (resumen)

| Método | Ruta | Descripción |
| --- | --- | --- |
| `POST` | `/reportes` | Carga un PDF y extrae sus datos |
| `POST` | `/reportes/lote` | Carga varios PDFs |
| `POST` | `/reportes/{id}/reprocesar` | Re-ejecuta la extracción de un reporte guardado |
| `GET` | `/reportes` | Lista reportes (`skip`, `limit`) |
| `GET` | `/reportes/{id}` | Detalle de un reporte |
| `GET` | `/reportes/{id}/extraccion` | Datos extraídos del reporte |
| `POST` | `/resumenes/generar` | Genera resumen para un rango de periodos |
| `GET` | `/resumenes` | Lista resúmenes |
| `GET` | `/resumenes/{id}` | Detalle de un resumen |
| `GET` | `/resumenes/{id}/comparar?periodo_anterior=` | Comparación entre periodos |
| `GET` | `/kpis` | Lista KPIs (`periodo`, `nombre_kpi`) |
| `GET` | `/kpis/tendencia?nombre=&periodos=` | Serie temporal de un KPI |
| `POST` | `/reportes/{id}/aprobacion` | Cambia el estado de aprobación de un reporte |
| `POST` | `/ia/maestros` | Registra un documento maestro (PDF o .txt) |
| `POST` | `/ia/maestros/texto` | Registra un documento maestro desde texto |
| `GET` | `/ia/maestros` | Lista documentos maestros |
| `GET` | `/ia/maestros/{id}` | Detalle de un documento maestro |
| `POST` | `/ia/mejorar` | IA propone versión mejorada de un informe de área |
| `POST` | `/ia/evaluar` | Evalúa un informe contra el documento maestro |
| `POST` | `/ia/consolidar` | Consolida informes aprobados en uno institucional |
| `GET` | `/ia/propuestas` | Lista propuestas de IA |
| `GET` | `/ia/propuestas/{id}` | Detalle de una propuesta |
| `POST` | `/ia/propuestas/{id}/aprobar` | Aprobación humana de una propuesta |
| `POST` | `/ia/propuestas/{id}/rechazar` | Rechazo humano de una propuesta |
| `GET` | `/ia/evaluaciones` | Lista evaluaciones maestro–estudiante |
| `GET` | `/ia/evaluaciones/{id}` | Detalle de una evaluación |
| `GET` | `/health` | Estado del servicio y BD |

Consulta la [documentación de la API](documentation/api-documentacion.md) para
curl y payloads; el spec OpenAPI se sirve en `/openapi.json`.

> En producción usa `-H "X-API-Key: <clave>"` en las rutas protegidas (ver
> `API_KEYS` más abajo).

## Despliegue

- **Docker Compose** (desarrollo/QA): ver `documentation/DEPLOY.md`.
- **Vercel + Neon** (producción, serverless con Swagger público): ver la sección
  "Despliegue en Vercel" en `documentation/DEPLOY.md`.

## Variables de entorno

| Variable | Default | Descripción |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./resumen_reportes.db` | Cadena SQLAlchemy de BD |
| `MLFLOW_TRACKING_URI` | `http://localhost:5000` | URI del servidor MLflow |
| `OPENAI_API_KEY` | *(vacía)* | Llave OpenAI; vacía ⇒ mock determinista |
| `OPENAI_MODEL` | `gpt-4o-mini` | Modelo LLM para resúmenes |
| `OCR_ENGINE` | `tesseract` | Motor OCR de respaldo |
| `MODELO_NOMBRE` | `resumen-plantilla` | Modelo registrado en MLflow |
| `MODELO_STAGE` | `latest` | Stage del modelo |
| `MAX_PDF_SIZE_MB` | `50` | Tamaño máximo del PDF |
| `EXTRACTION_CONFIG_PATH` | *(vacía)* | Ruta al YAML de extracción (default `config/02-config-extraction.yaml`) |
| `API_KEYS` | *(vacía)* | Claves `X-API-Key` separadas por coma; vacía ⇒ autenticación desactivada |
| `ALLOWED_ORIGINS` | `*` | Orígenes CORS permitidos separados por coma |
| `RATE_LIMIT_ENABLED` | `false` | Activa el rate limiting in-app por IP |
| `RATE_LIMIT_PER_MINUTE` | `120` | Límite global por IP/minuto |
| `RATE_LIMIT_IA_PER_MINUTE` | `30` | Límite para rutas `/ia/**` |
| `RATE_LIMIT_REPORTES_PER_MINUTE` | `20` | Límite para `POST /reportes*` |

> **Autenticación (producción):** si `API_KEYS` está configurada, los routers
> `/reportes`, `/resumenes`, `/kpis` e `/ia` exigen el header `X-API-Key`.
> `/health`, `/` y `/docs` quedan públicos. El rate limiting in-app activado con
> `RATE_LIMIT_ENABLED=1` se complementa con el firewall de Vercel.

La configuración de extracción (OCR, preprocesado, detección de tablas y
`max_pages`) se lee de `config/02-config-extraction.yaml`, con los mismos
valores por defecto que usa `training/train.py`.

## Pruebas

```bash
pytest -q
```

La suite cubre routers, repositorios, extracción, matchers de plantillas,
cálculo de KPIs, generación/comparación de resúmenes, el modo mock del LLM,
los casos de uso del módulo IA POA y el flujo de aprobación humana.
`conftest.py` configura una BD SQLite temporal para las pruebas.

## Documentación del dominio

- [01 – Especificación de dominio](documentation/01-especificacion-dominio.md)
- [02 – Diccionario de datos](documentation/02-diccionario-datos.md)
- [03 – Guía de plantillas](documentation/03-guia-plantillas.md)
- [API](documentation/api-documentacion.md)
- [Despliegue](documentation/DEPLOY.md)

## Cuadernos de análisis

- `notebooks/eda_reportes.ipynb` – Análisis exploratorio de los PDFs extraídos.
- `notebooks/ocr_analysis.ipynb` – Comparativa de motores OCR.
- `notebooks/kpi_validation.ipynb` – Validación de KPIs contra ground truth.
- `notebooks/resumen_evaluation.ipynb` – Evaluación de la calidad de resúmenes.

## Licencia

Uso interno. Sin garantía de ningún tipo — ver README de cada submódulo.