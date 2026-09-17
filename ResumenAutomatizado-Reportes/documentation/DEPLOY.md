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
| `API_KEYS` | *(vacía)* | no* | Claves `X-API-Key` separadas por coma. Vacía ⇒ autenticación desactivada; en producción configúrela siempre. |
| `ALLOWED_ORIGINS` | `*` | no | Orígenes CORS permitidos separados por coma (en producción ponga el dominio exacto). |
| `RATE_LIMIT_ENABLED` | `false` | no | Activa el rate limiting in-app (ventana deslizante por IP). |
| `RATE_LIMIT_PER_MINUTE` | `120` | no | Límite global por IP/minuto cuando `RATE_LIMIT_ENABLED=1`. |
| `RATE_LIMIT_IA_PER_MINUTE` | `30` | no | Límite para rutas `/ia/**`. |
| `RATE_LIMIT_REPORTES_PER_MINUTE` | `20` | no | Límite para `POST /reportes*`. |

\* Requerida para resúmenes LLM reales; el modo mock es suficiente para pruebas locales.
\*\* `API_KEYS` debe configurarse en producción para evitar uso indebido (uploads costosos y consumo de LLM).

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

## 10. Despliegue en Vercel + Neon (producción)

Despliegue serverless de la API con Swagger público en `/docs`. Requiere una BD
PostgreSQL externa: **Neon** (la BD de Vercel Storage también es compatible).

### 10.1 Requisitos

- `vercel` CLI ([instalar](https://vercel.com/docs/cli)):
  ```bash
  npm i -g vercel && vercel login
  ```
- Proyecto Neon con una base creada y su cadena de conexión
  `postgresql+psycopg2://user:pass@ep-xxx.aws.neon.tech/<db>?sslmode=require`.

### 10.2 Cambios de código aplicados para serverless

| Cambio | Motivación |
| --- | --- |
| `app/infrastructure/db/session.py` | `connect_args` solo para SQLite; `pool_pre_ping` + `connect_timeout` para PostgreSQL. |
| `app/infrastructure/api/auth.py` + `main.py` | Autenticación `X-API-Key` (tiempo constante) en routers `reportes`, `resumenes`, `kpis`, `informes_ia`; públicos: `/`, `/health`, `/docs`, `/openapi.json`. |
| `app/infrastructure/api/middleware/rate_limit.py` | Rate limiting in-app por IP (ventana deslizante) si `RATE_LIMIT_ENABLED=1`; buckets global `/ia/**` `/reportes`. |
| `main.py` CORS | Orígenes desde `ALLOWED_ORIGINS`, `allow_credentials=False`, métodos restringidos. |
| `cargar_reporte.py` | Validación de firma `%PDF-` además de extensión y tamaño máx. |
| `requirements.txt` / `requirements-train.txt` | El runtime de Vercel solo instala `requirements.txt` (sin `uvicorn`, `mlflow`, `scikit-learn`, `camelot`); las deps de entrenamiento quedan en `requirements-train.txt` (Docker). |

Ficheros de despliegue: `vercel.json` (`functions.app/main.py.maxDuration = 60`) y
`.vercelignore` (excluye `data/`, `training/`, `tests/`, `documentation/`, `.env`, etc.).

### 10.3 Configurar variables y desplegar

```bash
cd ResumenAutomatizado-Reportes

vercel link            # conecta con un proyecto (o crea uno) de Vercel
vercel env add DATABASE_URL production
vercel env add OPENAI_API_KEY production
vercel env add API_KEYS production
vercel env add OPENAI_MODEL production
vercel env add ALLOWED_ORIGINS production   # https://<proyecto>.vercel.app
vercel env add RATE_LIMIT_ENABLED production # 1
vercel deploy --prod
```

> En el dashboard de **Project Settings → Environment Variables** marque
> `DATABASE_URL`, `OPENAI_API_KEY` y `API_KEYS` como **Sensitive**.

Verificación:

```bash
curl https://<proyecto>.vercel.app/health            # {"status":"ok",database:"ok"}
curl https://<proyecto>.vercel.app/docs              # Swagger público
curl -H "X-API-Key: <clave>" https://<proyecto>.vercel.app/reportes   # 200
curl https://<proyecto>.vercel.app/reportes          # 401 sin clave
```

### 10.4 Seguridad recomendada en Vercel

1. **Firewall del proyecto** (dashboard): active **Attack Challenge Mode** (basic)
   y añada una regla de **rate limiting** global (~120 req/min por IP). El
   limitador in-app cubre rutas sensibles (`/ia/**`, `/reportes`) por si el
   firewall no está configurado.
2. Marque las variables sensibles como *Sensitive* (ver §10.3). No versiona `.env`.
3. Rotar `OPENAI_API_KEY` si se ha compartido en demos.
4. Registrar el dominio final en `ALLOWED_ORIGINS` y evitar `*` en producción.

### 10.5 Limitaciones en Vercel

| Limitación | Detalle |
| --- | --- |
| **OCR (Tesseract)** | El binario no existe en el runtime de Vercel. PDFs escaneados sin texto nativo quedarán con extracción pobre; el extractor degrada a texto nativo sin crashear. |
| **Tablas camelot** | Requiere ghostscript en runtime; se usa el fallback a `pdfplumber`. |
| **`data/pdfs`** | Es efímero (el filesystem es de sólo lectura desmochado); `POST /reportes` funciona leyendo el archivo temporal, pero la copia persistida no sobrevive a cold starts. |
| **Tamaño de función** | Si el build supera ~250 MB descomprimidos, active **Large Functions** (Fluid) con `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`. |
| **Estado del rate limiter** | En serverless es por instancia; es un complemento del firewall, no un límite global duro. |