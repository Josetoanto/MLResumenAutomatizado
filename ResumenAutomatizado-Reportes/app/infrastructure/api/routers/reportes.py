import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session

from app.application.cargar_reporte import CargarReporte, RegistroDuplicadoError
from app.application.informes_ia import (
    CambiarEstadoAprobacion,
    ReporteNoEncontradoError as InformesIAReporteNoEncontrado,
)
from app.application.procesar_lote import ProcesarLote
from app.application.reprocesar_reporte import (
    ReprocesarReporte,
    ReporteNoEncontradoError,
    PdfOrigenFaltanteError,
)
from app.config import settings
from app.domain.entities import Extraccion
from app.domain.ports import IReporteRepo, IExtraccionRepo
from app.infrastructure.api.schemas import (
    ReporteResponse,
    ExtraccionResponse,
    AprobacionReporteRequest,
)
from app.infrastructure.db.session import get_session
from app.infrastructure.db.repos import (
    ReporteRepo,
    ExtraccionRepo,
    KPIRepo,
)
from app.infrastructure.ml.kpi_calculator import calculate_kpis

router = APIRouter(prefix="/reportes", tags=["reportes"])

UPLOAD_DIR = Path("data/pdfs")
CHUNK_SIZE = 1024 * 1024


def _build_cargar_reporte(session: Session) -> CargarReporte:
    return CargarReporte(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        pdf_storage_dir=str(UPLOAD_DIR),
    )


def _build_reprocesar(session: Session) -> ReprocesarReporte:
    return ReprocesarReporte(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        kpi_repo=KPIRepo(session),
        pdf_storage_dir=str(UPLOAD_DIR),
    )


def _es_pdf(filename: str | None) -> bool:
    return bool(filename) and Path(filename).name.lower().endswith(".pdf")


def _guardar_en_disco(file: UploadFile) -> str:
    """Vuelca un UploadFile a un temporal validando límite de tamaño por chunks."""
    tamano_max = settings.MAX_PDF_SIZE_MB * 1024 * 1024

    content_length = file.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > tamano_max:
                raise HTTPException(
                    status_code=400,
                    detail=f"PDF excede el tamaño máximo de {settings.MAX_PDF_SIZE_MB} MB",
                )
        except ValueError:
            pass

    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    total = 0
    try:
        while True:
            chunk = file.file.read(CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > tamano_max:
                tmp.close()
                Path(tmp.name).unlink(missing_ok=True)
                raise HTTPException(
                    status_code=400,
                    detail=f"PDF excede el tamaño máximo de {settings.MAX_PDF_SIZE_MB} MB",
                )
            tmp.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Error leyendo el archivo: {exc}")
    tmp.flush()
    tmp.close()
    return tmp.name


def _calcular_y_guardar_kpis(
    session: Session, reporte_id: int, periodo: str
) -> None:
    extraccion = ExtraccionRepo(session).get_by_reporte_id(reporte_id)
    if extraccion is None:
        return
    kpis = calculate_kpis(extraccion.datos_extraidos, reporte_id, periodo)
    if kpis:
        KPIRepo(session).save_bulk(kpis)


@router.post("", status_code=201)
def subir_reporte(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> dict:
    if not _es_pdf(file.filename):
        raise HTTPException(status_code=400, detail="Se requiere un archivo PDF")

    tmp_path = _guardar_en_disco(file)
    nombre = Path(file.filename).name
    try:
        cargar = _build_cargar_reporte(session)
        reporte = cargar.execute(tmp_path, nombre)
        _calcular_y_guardar_kpis(session, reporte.id, reporte.periodo)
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
    originales: dict[str, str] = {}
    for file in files:
        if not _es_pdf(file.filename):
            continue
        ruta = _guardar_en_disco(file)
        rutas.append(ruta)
        originales[ruta] = Path(file.filename).name

    try:
        resultado = procesador.execute(rutas, nombres_originales=originales)
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error en el lote: {exc}")
    finally:
        for ruta in rutas:
            Path(ruta).unlink(missing_ok=True)

    for reporte in resultado.reportes:
        _calcular_y_guardar_kpis(session, reporte.id, reporte.periodo)

    return {
        "procesados": resultado.procesados,
        "reportes": [r.id for r in resultado.reportes],
        "errores": resultado.errores,
    }


@router.post("/{reporte_id}/reprocesar", status_code=200)
def reprocesar_reporte(
    reporte_id: int,
    session: Session = Depends(get_session),
) -> dict:
    try:
        reprocesar = _build_reprocesar(session)
        reporte = reprocesar.execute(reporte_id)
    except ReporteNoEncontradoError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PdfOrigenFaltanteError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error reprocesando: {exc}")

    extraccion_repo = ExtraccionRepo(session)
    extraccion = extraccion_repo.get_by_reporte_id(reporte.id)
    return {
        "reporte_id": reporte.id,
        "estado_procesamiento": reporte.estado_procesamiento,
        "confianza_ocr": extraccion.confianza_ocr if extraccion else None,
    }


@router.post("/{reporte_id}/aprobacion", status_code=200, response_model=ReporteResponse)
def cambiar_estado_aprobacion(
    reporte_id: int,
    solicitud: AprobacionReporteRequest,
    session: Session = Depends(get_session),
) -> ReporteResponse:
    try:
        reporte = CambiarEstadoAprobacion(ReporteRepo(session)).execute(
            reporte_id, solicitud.estado
        )
    except InformesIAReporteNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error cambiando estado: {exc}")
    return ReporteResponse(
        id=reporte.id,
        nombre_archivo=reporte.nombre_archivo,
        fecha_reporte=reporte.fecha_reporte.isoformat(),
        periodo=reporte.periodo,
        municipio_area=reporte.municipio_area,
        hash_archivo=reporte.hash_archivo,
        estado_procesamiento=reporte.estado_procesamiento,
        estado_aprobacion=reporte.estado_aprobacion,
        creado_en=reporte.creado_en,
    )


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
            estado_aprobacion=r.estado_aprobacion,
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
        estado_aprobacion=reporte.estado_aprobacion,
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