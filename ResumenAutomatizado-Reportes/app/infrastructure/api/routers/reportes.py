import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session

from app.application.cargar_reporte import CargarReporte, RegistroDuplicadoError
from app.application.procesar_lote import ProcesarLote
from app.domain.entities import Extraccion
from app.domain.ports import IReporteRepo, IExtraccionRepo
from app.infrastructure.api.schemas import ReporteResponse, ExtraccionResponse
from app.infrastructure.db.session import get_session
from app.infrastructure.db.repos import ReporteRepo, ExtraccionRepo, KPIRepo
from app.infrastructure.ml.kpi_calculator import calculate_kpis

router = APIRouter(prefix="/reportes", tags=["reportes"])

UPLOAD_DIR = Path("data/pdfs")


def _build_cargar_reporte(session: Session) -> CargarReporte:
    return CargarReporte(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        pdf_storage_dir=str(UPLOAD_DIR),
    )


@router.post("", status_code=201)
def subir_reporte(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> dict:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Se requiere un archivo PDF")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        contenido = file.file.read()
        tmp.write(contenido)
        tmp_path = tmp.name

    try:
        cargar = _build_cargar_reporte(session)
        reporte = cargar.execute(tmp_path, file.filename)

        extraccion = ExtraccionRepo(session).get_by_reporte_id(reporte.id)
        if extraccion is not None:
            kpis = calculate_kpis(
                extraccion.datos_extraidos,
                reporte.id,
                reporte.periodo,
            )
            if kpis:
                KPIRepo(session).save_bulk(kpis)
    except RegistroDuplicadoError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error procesando PDF: {exc}")
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    return {
        "reporte_id": reporte.id,
        "nombre_archivo": reporte.nombre_archivo,
        "periodo": reporte.periodo,
        "estado_procesamiento": reporte.estado_procesamiento,
    }


@router.post("/lote", status_code=201)
def subir_lote(
    files: list[UploadFile] = File(...),
    session: Session = Depends(get_session),
) -> dict:
    cargar = _build_cargar_reporte(session)
    procesador = ProcesarLote(cargar, ReporteRepo(session))

    rutas: list[str] = []
    for file in files:
        if not file.filename or not file.filename.lower().endswith(".pdf"):
            continue
        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        tmp.write(file.file.read())
        tmp.close()
        rutas.append(tmp.name)

    try:
        reportes = procesador.execute(rutas)
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error en el lote: {exc}")
    finally:
        for ruta in rutas:
            Path(ruta).unlink(missing_ok=True)

    return {"procesados": len(reportes), "reportes": [r.id for r in reportes]}


@router.get("", response_model=list[ReporteResponse])
def listar_reportes(
    skip: int = 0,
    limit: int = 100,
    session: Session = Depends(get_session),
) -> list[ReporteResponse]:
    repositorio: IReporteRepo = ReporteRepo(session)
    reportes = repositorio.list_all(skip=skip, limit=limit)
    return [
        ReporteResponse(
            id=r.id,
            nombre_archivo=r.nombre_archivo,
            fecha_reporte=r.fecha_reporte.isoformat(),
            periodo=r.periodo,
            municipio_area=r.municipio_area,
            hash_archivo=r.hash_archivo,
            estado_procesamiento=r.estado_procesamiento,
            creado_en=r.creado_en,
        )
        for r in reportes
    ]


@router.get("/{reporte_id}", response_model=ReporteResponse)
def obtener_reporte(
    reporte_id: int,
    session: Session = Depends(get_session),
) -> ReporteResponse:
    repositorio: IReporteRepo = ReporteRepo(session)
    reporte = repositorio.get_by_id(reporte_id)
    if not reporte:
        raise HTTPException(status_code=404, detail="Reporte no encontrado")
    return ReporteResponse(
        id=reporte.id,
        nombre_archivo=reporte.nombre_archivo,
        fecha_reporte=reporte.fecha_reporte.isoformat(),
        periodo=reporte.periodo,
        municipio_area=reporte.municipio_area,
        hash_archivo=reporte.hash_archivo,
        estado_procesamiento=reporte.estado_procesamiento,
        creado_en=reporte.creado_en,
    )


@router.get("/{reporte_id}/extraccion", response_model=ExtraccionResponse)
def obtener_extraccion(
    reporte_id: int,
    session: Session = Depends(get_session),
) -> ExtraccionResponse:
    repositorio: IExtraccionRepo = ExtraccionRepo(session)
    extraccion = repositorio.get_by_reporte_id(reporte_id)
    if not extraccion:
        raise HTTPException(status_code=404, detail="Extracción no encontrada")
    return ExtraccionResponse(
        id=extraccion.id,
        reporte_id=extraccion.reporte_id,
        datos_extraidos=extraccion.datos_extraidos,
        confianza_ocr=extraccion.confianza_ocr,
        tiempo_procesamiento=extraccion.tiempo_procesamiento,
    )