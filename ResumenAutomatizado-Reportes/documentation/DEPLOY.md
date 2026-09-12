# Guía de Despliegue

> **Requisitos:** Docker ≥ 20.10 con Docker Compose v2, Python 3.13 (desarrollo local).

## 1. Arquitectura de despliegue

```
                    ┌───────────────────────┐
   Puerto 8000 ────▶│         API           │  uvicorn app.main:app
                    │  FastAPI / SQLModel   │  code:/code + config:/config
                    └──────────┬────────────┘
                               │
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
       ┌─────────────┐  ┌─────────────┐  ┌──────────────┐
       │    API      │  │   DB        │  │   MLflow     │
       │  PostgreSQL │  │  mlflow.db  │  │  /mlflow/*   │
       │  :5432      │  └─────────────┘  │  UI :5000    │
       └─────────────┘                   └──────────────┘
            volumen: pgdata                  volumen: mlflow-data
```

## 2. Puesta en marcha con Docker Compose

```bash
docker compose build
docker compose up -d
docker compose ps
```

Los tres servicios quedan disponibles:

| Servicio | URL |
| --- | --- |
| API (Swagger UI) | `http://localhost:8000/docs` |
| API (spec OpenAPI) | `http://localhost:8000/openapi.json` |
| PostgreSQL | `localhost:5432` (user/pass/db: `reportes`) |
| MLflow UI | `http://localhost:5000` |

Verificación rápida:

```bash
curl -s http://localhost:8000/health
# {"status":"ok","service":"resumen-automatizado-reportes","database":"ok", ...}
```

Detección de tablas (`camelot-py`) es opcional; instale la dependencia
`"camelot-py[base]"` dentro del contenedor si desea extracción `lattice` de tablas.
Sin ella la API sigue funcionando con texto nativo.

### Servicios

`docker-compose.yml` define:

- **db**: `postgres:16-alpine`, healthcheck `pg_isready`, volumen `pgdata`.
- **mlflow**: `ghcr.io/mlflow/mlflow:v2.12.2`, backend SQLite `sqlite:///mlflow/mlflow.db`, artefactos en `/mlflow/artifacts`, volumen `mlflow-data`.
- **api**: construida desde `Dockerfile`, puerto `8000`, `env_file: .env`, volúmenes `app:/code/app`, `config:/code/config` y `uploads:/code/uploads`, comando `uvicorn app.main:app --reload`.

## 3. Desarrollo local (sin Docker)

### 3.1 Entorno virtual y dependencias

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Dependencias opcionales de análisis (notebooks, camelot, carga de modelos):

```bash
pip install -r requirements-analisis.txt
```

### 3.2 Configuración

```bash
cp .env.example .env
```

> Edite `.env` según su entorno (ver tabla de variables en §5).

### 3.3 Arrancar la API

```bash
uvicorn app.main:app --reload --port 8000
```

La primera invocación crea automáticamente las tablas de la base de datos
(`init_db()` en el `lifespan` de la aplicación).

### 3.4 Generar datos de ejemplo

```bash
python documentation/scripts/generar_reportes_ejemplo.py
```

Crea 3 PDFs en `documentation/reportes_ejemplo/` y los ground truths en
`documentation/ground_truth/`.

## 4. Pruebas

```bash
# Toda la suite (usa FastAPI TestClient con BD SQLite de prueba)
pytest -q
```

| Suite | Archivo | Qué prueba |
| --- | --- | --- |
| Reportes | `tests/test_reportes.py` | subida, deduplicación (409), listado, extracción |
| Extracción | `tests/test_extraccion.py` | parser, extractor, confianza |
| Plantillas | `tests/test_plantilla_matcher.py` | matchers de plantillas |
| KPIs | `tests/test_kpis.py` | cálculo y tendencias |
| Resúmenes | `tests/test_resumenes.py` | generación, listado, comparación |
| LLM mock | `tests/test_llm_mock.py` | generación sin API key |
| Salud | `tests/test_health.py` | `/health` |
| BD | `tests/test_db_repo.py` | repositorios |

## 5. Variables de entorno

| Variable | Default | Obligatoria | Descripción |
| --- | --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./resumen_reportes.db` | no | Cadena de conexión SQLAlchemy. En Compose: `postgresql+psycopg2://reportes:reportes@db:5432/reportes`. |
| `MLFLOW_TRACKING_URI` | `http://localhost:5000` | no | URI del servidor MLflow para registrar experimentos. |
| `OPENAI_API_KEY` | *(vacía)* | no* | Llave de OpenAI. Sin ella la generación usa un **mock determinista** (útil en dev/CI). |
| `OPENAI_MODEL` | `gpt-4o-mini` | no | Modelo LLM usado en `ResumenLLM`. |
| `OCR_ENGINE` | `tesseract` | no | Motor OCR de respaldo cuando el PDF no tiene texto nativo. |
| `MODELO_NOMBRE` | `resumen-plantilla` | no | Nombre del modelo registrado en MLflow (reportado en `/health`). |
| `MODELO_STAGE` | `latest` | no | Stage del modelo (reportado en `/health`). |
| `MAX_PDF_SIZE_MB` | `50` | no | Límite de tamaño de archivo aceptado por `POST /reportes`. |

\* Requerida para resúmenes LLM reales; el modo mock es suficiente para pruebas locales.

## 6. Acceso a la UI de MLflow

1. Levante los servicios: `docker compose up -d mlflow`.
2. Abra `http://localhost:5000`.
3. Los experimentos registrados por `training/train.py` aparecen en la UI con
   métricas como `kpi_accuracy`, `extraction_quality` y `extraction_quality_sin_gt`
   (ver `app/infrastructure/ml/quality_scorer.py`).

Entrenamiento y registro local:

```bash
python training/train.py            # entrena y registra el modelo en MLflow
python training/validar.py          # valida el modelo registrado
```

> Para apuntar el cliente MLflow al servidor local use:
> `export MLFLOW_TRACKING_URI=http://localhost:5000`

## 7. Logs y volúmenes

```bash
docker compose logs -f api
docker compose logs -f db
docker compose ps
```

| Volumen | Contenido |
| --- | --- |
| `pgdata` | Datos de PostgreSQL |
| `mlflow-data` | Backend SQLite + artefactos del servidor MLflow |
| `uploads` | (montado sobre el contenedor de API) |

Limpieza total (borra datos y volúmenes):

```bash
docker compose down -v
```

## 8. Orden de inicio y dependencias

El servicio `api` espera al healthcheck de `db` (`condition: service_healthy`).
`mlflow` no tiene healthcheck; se usa `service_started`. Si la API arranca antes
que MLflow, no hay fricción: MLflow solo se usa al entrenar/validar y sus
métricas se registran con `try/except`.

## 9. Solución de problemas

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| `409 El PDF ya fue procesado` | Duplicado por SHA-256 | Reuse el mismo PDF o borre el registro previo. |
| `sqlite database is locked` | Varios procesos sobre SQLite | Use PostgreSQL (variable `DATABASE_URL`). |
| La extracción no tiene `tablas` | `camelot-py` no instalado | `pip install "camelot-py[base]"` y reinicie la API. |
| El resumen sale `[RESUMEN GENERADO EN MODO MOCK...]` | `OPENAI_API_KEY` vacía | Configure la llave en `.env`. |
| No puedo usar tesseract en macOS | Binario no instalado | `brew install tesseract` (o `apt-get` en Linux). |