from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.infrastructure.api.schemas import KPIResponse, KPIsResponse
from app.infrastructure.db.models import KPI as KPIModel
from app.infrastructure.db.session import get_session
from app.infrastructure.db.repos import KPIRepo

router = APIRouter(prefix="/kpis", tags=["kpis"])


@router.get("", response_model=KPIsResponse)
def listar_kpis(
    periodo: str | None = None,
    nombre_kpi: str | None = None,
    session: Session = Depends(get_session),
) -> KPIsResponse:
    models = session.exec(select(KPIModel)).all()
    if periodo:
        models = [m for m in models if m.periodo == periodo]
    if nombre_kpi:
        models = [m for m in models if m.nombre_kpi == nombre_kpi]
    return KPIsResponse(
        kpis=[_response(m) for m in models],
        total=len(models),
    )


@router.get("/tendencia", response_model=list[KPIResponse])
def tendencia_kpi(
    nombre: str,
    periodos: int = 3,
    session: Session = Depends(get_session),
) -> list[KPIResponse]:
    repo = KPIRepo(session)
    kpis = repo.get_tendencia(nombre, periods=periodos)
    if not kpis:
        raise HTTPException(status_code=404, detail=f"No hay KPIs para '{nombre}'")
    return [
        KPIResponse(
            id=k.id,
            reporte_id=k.reporte_id,
            nombre_kpi=k.nombre_kpi,
            valor=k.valor,
            unidad=k.unidad,
            periodo=k.periodo,
            calculado_en=k.calculado_en,
        )
        for k in kpis
    ]


def _response(m: KPIModel) -> KPIResponse:
    return KPIResponse(
        id=m.id,
        reporte_id=m.reporte_id,
        nombre_kpi=m.nombre_kpi,
        valor=m.valor,
        unidad=m.unidad,
        periodo=m.periodo,
        calculado_en=m.calculado_en,
    )