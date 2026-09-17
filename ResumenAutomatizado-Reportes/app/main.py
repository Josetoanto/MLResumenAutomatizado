from contextlib import asynccontextmanager

from fastapi import FastAPI, Security
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.infrastructure.db.session import init_db
from app.infrastructure.api.auth import require_api_key
from app.infrastructure.api.middleware.rate_limit import RateLimitMiddleware
from app.infrastructure.api.routers import health, reportes, resumenes, kpis, informes_ia


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="ResumenAutomatizado-Reportes",
    description="API para extracción de datos de reportes PDF y generación de resúmenes.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(reportes.router, dependencies=[Security(require_api_key)])
app.include_router(resumenes.router, dependencies=[Security(require_api_key)])
app.include_router(kpis.router, dependencies=[Security(require_api_key)])
app.include_router(informes_ia.router, dependencies=[Security(require_api_key)])


@app.get("/")
def root() -> dict:
    return {"status": "ok", "service": "ResumenAutomatizado-Reportes"}