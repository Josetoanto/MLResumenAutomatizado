# Resumen del proyecto

## 1. Propósito
Este repositorio contiene un servicio web (API) que apoya el seguimiento de indicadores institucionales y del Programa Operativo Anual (POA) en la Universidad Politécnica de Chiapas. El servicio recibe reportes en formato PDF, extrae su contenido, calcula indicadores clave de desempeño (KPI) y genera resúmenes ejecutivos. También incluye funciones de apoyo para la revisión de informes de área: mejora de redacción, evaluación contra un documento maestro y consolidación de informes aprobados. Las propuestas generadas por IA son preliminares y requieren revisión humana.

## 2. Arquitectura
La aplicación está organizada en capas, con separación entre dominio, casos de uso e infraestructura:

- `app/domain/`: entidades y contratos (puertos) que definen qué necesita el sistema (repositorios, extracción, generación de resúmenes/asistencia).
- `app/application/`: casos de uso que coordinan el flujo de negocio (por ejemplo, carga de reportes, reprocesamiento, generación y comparación de resúmenes, mejora/evaluación/consolidación de informes y gestión de aprobaciones).
- `app/infrastructure/`: adaptadores concretos.
  - `api/`: aplicación FastAPI, rutas, esquemas y dependencias (autenticación por clave y límite de peticiones).
  - `db/`: modelos y repositorios de persistencia (SQLModel/SQLAlchemy).
  - `extraction/`: lectura de PDF y detección de tablas.
  - `ml/`: cálculo de KPI y generación de texto (LLM).
- `config/`: configuración de extracción (`02-config-extraction.yaml`) y plantillas de prompts.
- `tests/` y `tests_lote/`: pruebas automatizadas.
- `documentation/`: documentación funcional y técnica del repositorio.

## 3. Flujo de procesamiento de un PDF
1. **Recepción y validación.** El endpoint de carga recibe un archivo por formulario. Se valida que sea PDF y que no exceda el tamaño máximo configurado (`MAX_PDF_SIZE_MB`).
2. **Almacenamiento y deduplicación.** El caso de uso `CargarReporte` guarda el archivo y evita duplicados mediante una huella (hash) del contenido; si el PDF ya fue procesado, se rechaza la carga duplicada.
3. **Extracción.** Se obtiene texto, metadatos y tablas del PDF. La extracción es híbrida: usa texto nativo y aplica OCR de respaldo cuando una página tiene poco texto (configuración en `config/02-config-extraction.yaml`). Las tablas se detectan con una estrategia en cascada (camelot cuando está disponible y pdfplumber como respaldo).
4. **Cálculo de KPI.** A partir de los datos extraídos se calculan indicadores (totales, promedios y variaciones) y se guardan asociados al reporte y su periodo.
5. **Persistencia y estado.** Se registran el reporte, la extracción y los KPI; el reporte queda con un estado de procesamiento (por ejemplo, completado o error). Existe la opción de reprocesar un reporte ya almacenado para volver a ejecutar extracción y KPI.
6. **Resumen y revisión.** Con los KPI y reportes de un rango de periodos se genera un resumen narrativo o una comparación entre periodos. En el módulo de informes POA, la IA genera propuestas (mejora, evaluación, consolidación) que quedan sujetas a aprobación o rechazo humano.

## 4. Endpoints principales
Base de la API: servicio FastAPI (`/` devuelve el estado básico y `/health` el estado del servicio/base de datos).

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Estado del servicio y la base de datos. |
| POST | `/reportes` | Carga un PDF y ejecuta extracción y cálculo de KPI. |
| POST | `/reportes/lote` | Carga varios PDF en una sola solicitud. |
| POST | `/reportes/{reporte_id}/reprocesar` | Reprocesa un reporte almacenado. |
| GET | `/reportes` / `/reportes/{id}` | Lista reportes u obtiene un detalle. |
| GET | `/reportes/{id}/extraccion` | Consulta la extracción de un reporte. |
| POST | `/reportes/{id}/aprobacion` | Cambia el estado de aprobación de un reporte. |
| POST | `/resumenes/generar` | Genera un resumen para un rango de periodos. |
| GET | `/resumenes` / `/resumenes/{id}` | Lista u obtiene resúmenes. |
| GET | `/resumenes/{id}/comparar?periodo_anterior=` | Compara periodos. |
| GET | `/kpis` | Lista KPI (filtros por periodo y nombre). |
| GET | `/kpis/tendencia?nombre=&periodos=` | Serie temporal de un KPI. |
| POST | `/ia/maestros` / `/ia/maestros/texto` | Registra un documento maestro (archivo o texto). |
| GET | `/ia/maestros` / `/ia/maestros/{id}` | Consulta documentos maestros. |
| POST | `/ia/mejorar` | Genera propuesta de mejora de un informe. |
| POST | `/ia/evaluar` | Evalúa un informe contra un documento maestro. |
| POST | `/ia/consolidar` | Consolida informes aprobados en un periodo. |
| GET | `/ia/propuestas` / `/ia/evaluaciones` | Consulta propuestas y evaluaciones. |
| POST | `/ia/propuestas/{id}/aprobar` / `rechazar` | Registra decisión humana sobre una propuesta. |

Notas:
- Las rutas de negocio (`/reportes`, `/resumenes`, `/kpis`, `/ia`) pueden protegerse con el encabezado `X-API-Key` cuando se configuran claves de API.
- La referencia detallada de esquemas y respuestas está en `documentation/api-documentacion.md` y en la documentación interactiva (`/docs`).

## 5. Configuración
La configuración se realiza por variables de entorno (archivo `.env`, ver `.env.example`). No se deben incluir valores reales de credenciales en el repositorio.

| Variable | Propósito (ejemplo/forma) |
|---|---|
| `DATABASE_URL` | Cadena de conexión de la base de datos (SQLite local por defecto; PostgreSQL en despliegue). |
| `MLFLOW_TRACKING_URI` | Dirección del servidor de seguimiento de experimentos. |
| `OPENAI_API_KEY` | Clave del proveedor de LLM (vacía = modo simulado/sin llamada externa). |
| `OPENAI_MODEL` | Modelo de lenguaje a utilizar. |
| `OCR_ENGINE` | Motor de OCR (por defecto `tesseract`). |
| `MODELO_NOMBRE` / `MODELO_STAGE` | Identificación del modelo registrado para inferencia. |
| `MAX_PDF_SIZE_MB` | Límite de tamaño de carga de PDF. |
| `API_KEYS` | Lista de claves para proteger la API (opcional en local). |
| `ALLOWED_ORIGINS` | Orígenes permitidos para CORS. |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_*` | Activación y límites de peticiones por minuto. |

Valores reales, tokens, contraseñas y URL privadas: **Pendiente de confirmar** en el entorno de despliegue (no se documentan en este archivo).

## 6. Ejecución y pruebas
### Ejecución local
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Sin configurar base de datos externa, la aplicación usa SQLite local; si no se define una clave de LLM, la generación opera en modo simulado.

### Ejecución con Docker
```bash
docker compose build
docker compose up -d
curl -s http://localhost:8000/health
```

### Pruebas
```bash
pytest
```
Las pruebas automatizadas se ubican en `tests/` y `tests_lote/` (configuración en `pytest.ini`).

## 7. Alcance y pendientes
- Este documento describe únicamente el contenido del repositorio `ResumenAutomatizado-Reportes`.
- Integración con otros sistemas institucionales (backend/plataforma de planeación): **Pendiente de confirmar**.
- Evidencia de ejecución en un entorno productivo y URL de despliegue vigente: **Pendiente de confirmar**.
- Resultados de validación con datos reales de la institución: **Pendiente de confirmar** (el repositorio incluye ejemplos sintéticos y pruebas).
