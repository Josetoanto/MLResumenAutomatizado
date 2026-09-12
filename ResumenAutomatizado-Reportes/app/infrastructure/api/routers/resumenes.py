from fastapi import APIRouter, Body, Depends, HTTPException
from sqlmodel import Session

from app.application.comparar_periodos import CompararPeriodos
from app.application.generar_resumen import GenerarResumen
from app.infrastructure.api.schemas import (
    ResumenGenerarRequest,
    ResumenResponse,
)
from app.infrastructure.db.session import get_session
from app.infrastructure.db.repos import ResumenRepo, KPIRepo, ReporteRepo
from app.infrastructure.ml.resumen_llm import ResumenLLM

router = APIRouter(prefix="/resumenes", tags=["resumenes"])


def _build_generador(session: Session) -> GenerarResumen:
    return GenerarResumen(
        resumen_repo=ResumenRepo(session),
        kpi_reader=KPIRepo(session),
        reporte_reader=ReporteRepo(session),
        generador=ResumenLLM(),
    )


def _build_comparador(session: Session) -> CompararPeriodos:
    return CompararPeriodos(
        resumen_repo=ResumenRepo(session),
        kpi_reader=KPIRepo(session),
        reporte_reader=ReporteRepo(session),
        generador=ResumenLLM(),
    )


@router.post("/generar", status_code=201, response_model=ResumenResponse)
def generar_resumen(
    solicitud: ResumenGenerarRequest = Body(...),
    session: Session = Depends(get_session),
) -> ResumenResponse:
    try:
        resumen = _build_generador(session).execute(
            solicitud.periodo_inicio, solicitud.periodo_fin
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error generando resumen: {exc}")

    return ResumenResponse(
        id=resumen.id,
        periodo_inicio=resumen.periodo_inicio,
        periodo_fin=resumen.periodo_fin,
        reportes_incluidos=resumen.reportes_incluidos,
        kpis_consolidados=resumen.kpis_consolidados,
        texto_narrativo=resumen.texto_narrativo,
        modelo_llm_usado=resumen.modelo_llm_usado,
        creado_en=resumen.creado_en,
    )


@router.get("", response_model=list[ResumenResponse])
def listar_resumenes(
    skip: int = 0,
    limit: int = 100,
    session: Session = Depends(get_session),
) -> list[ResumenResponse]:
    repo = ResumenRepo(session)
    resumenes = repo.list_all(skip=skip, limit=limit)
    return [
        ResumenResponse(
            id=r.id,
            periodo_inicio=r.periodo_inicio,
            periodo_fin=r.periodo_fin,
            reportes_incluidos=r.reportes_incluidos,
            kpis_consolidados=r.kpis_consolidados,
            texto_narrativo=r.texto_narrativo,
            modelo_llm_usado=r.modelo_llm_usado,
            creado_en=r.creado_en,
        )
        for r in resumenes
    ]


@router.get("/{resumen_id}", response_model=ResumenResponse)
def obtener_resumen(
    resumen_id: int,
    session: Session = Depends(get_session),
) -> ResumenResponse:
    resumen = ResumenRepo(session).get_by_id(resumen_id)
    if not resumen:
        raise HTTPException(status_code=404, detail="Resumen no encontrado")
    return ResumenResponse(
        id=resumen.id,
        periodo_inicio=resumen.periodo_inicio,
        periodo_fin=resumen.periodo_fin,
        reportes_incluidos=resumen.reportes_incluidos,
        kpis_consolidados=resumen.kpis_consolidados,
        texto_narrativo=resumen.texto_narrativo,
        modelo_llm_usado=resumen.modelo_llm_usado,
        creado_en=resumen.creado_en,
    )


@router.get("/{resumen_id}/comparar")
def comparar_resumen(
    resumen_id: int,
    periodo_anterior: str,
    session: Session = Depends(get_session),
) -> dict:
    resumen = ResumenRepo(session).get_by_id(resumen_id)
    if not resumen:
        raise HTTPException(status_code=404, detail="Resumen no encontrado")
    try:
        return _build_comparador(session).execute(
            periodo_anterior, resumen.periodo_inicio
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error comparando periodos: {exc}")