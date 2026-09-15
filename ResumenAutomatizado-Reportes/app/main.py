from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.infrastructure.db.session import init_db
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(reportes.router)
app.include_router(resumenes.router)
app.include_router(kpis.router)
app.include_router(informes_ia.router)


@app.get("/")
def root() -> dict:
    return {"status": "ok", "service": "ResumenAutomatizado-Reportes"}