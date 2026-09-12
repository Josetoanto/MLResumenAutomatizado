from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.pool import StaticPool

try:
    import fitz
except ImportError:  # pragma: no cover
    import pymupdf as fitz


@pytest.fixture
def tmp_pdf(tmp_path: Path) -> Path:
    """Crea un PDF valido de 1 pagina con texto nativo extraible."""
    pdf_path = tmp_path / "reporte_muestra.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Reporte mensual de ingresos 2025")
    page.insert_text((72, 104), "Municipio: Centro")
    page.insert_text((72, 136), "Ingresos totales: 100000")
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


@pytest.fixture
def pdf_bytes(tmp_pdf: Path) -> bytes:
    """Contenido bruto del PDF generado, util para subidas multipart."""
    return tmp_pdf.read_bytes()


@pytest.fixture
def test_session():
    """Sesion SQLAlchemy/SQLModel sobre SQLite en memoria con todas las tablas."""
    from sqlmodel import Session, SQLModel, create_engine

    from app.infrastructure.db import models  # noqa: F401  # registra tablas

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(test_session):
    """TestClient de FastAPI con la sesion de prueba inyectada via dependency override."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.infrastructure.api.routers import health, reportes
    from app.infrastructure.db.session import get_session

    app = FastAPI()
    app.include_router(health.router)
    app.include_router(reportes.router)
    app.dependency_overrides[get_session] = lambda: test_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def mock_reporte_data() -> dict:
    """Datos de ejemplo para crear un registro Reporte."""
    return {
        "nombre_archivo": "reporte_febrero_2025.pdf",
        "fecha_reporte": date(2025, 2, 15),
        "periodo": "2025-02",
        "municipio_area": "Centro",
        "hash_archivo": "9c7f3f0a1b2c3d4e5f6a7b8c9d0e1f2a",
        "estado_procesamiento": "pendiente",
    }


@pytest.fixture
def sample_extracted_data() -> dict:
    """Salida de extraccion de muestra: tablas, texto y metadatos."""
    return {
        "tables": [
            {
                "headers": ["fecha", "municipio", "ingresos", "egresos"],
                "rows": [
                    ["2025-02-01", "Centro", 1200.0, 800.0],
                    ["2025-02-02", "Centro", 1350.0, 900.0],
                    ["2025-02-03", "Centro", 1100.0, 750.0],
                ],
            }
        ],
        "text": "Reporte de ingresos y egresos del municipio Centro para febrero de 2025.",
        "metadata": {
            "paginas": 1,
            "plantilla": "plantilla_ingresos",
            "confianza_ocr": 0.95,
            "tiempo_procesamiento": 1.24,
        },
    }


@pytest.fixture
def sample_kpis() -> list[dict]:
    """KPIs de ejemplo derivados de sample_extracted_data."""
    return [
        {"nombre_kpi": "total_ingresos", "valor": 3650.0, "unidad": "monto", "periodo": "2025-02"},
        {"nombre_kpi": "promedio_ingresos", "valor": 1216.67, "unidad": "monto", "periodo": "2025-02"},
        {"nombre_kpi": "variacion_ingresos", "valor": -8.33, "unidad": "porcentaje", "periodo": "2025-02"},
        {"nombre_kpi": "total_egresos", "valor": 2450.0, "unidad": "monto", "periodo": "2025-02"},
    ]