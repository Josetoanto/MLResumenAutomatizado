from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlmodel import Session

from app.config import settings
from app.infrastructure.api.schemas import HealthResponse
from app.infrastructure.db.session import get_session

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(session: Session = Depends(get_session)) -> HealthResponse:
    try:
        session.exec(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"

    return HealthResponse(
        status="ok",
        service="resumen-automatizado-reportes",
        database=db_status,
        modelo=settings.MODELO_NOMBRE,
        stage=settings.MODELO_STAGE,
    )