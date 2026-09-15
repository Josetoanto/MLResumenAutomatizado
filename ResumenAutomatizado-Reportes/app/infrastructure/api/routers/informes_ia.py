import json
import tempfile
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from sqlmodel import Session

from app.application.informes_ia import (
    MejorarInforme,
    EvaluarInformeMaestro,
    ConsolidarInstitucional,
    GestionarPropuesta,
    CambiarEstadoAprobacion,
    ReporteNoEncontradoError,
    MaestroNoEncontradoError,
    PropuestaNoEncontradaError,
    TextoExtraidoNoDisponibleError,
    EvaluacionInformeError,
    GestionarPropuestaError,
)
from app.domain.entities import DocumentoMaestro
from app.infrastructure.api.schemas import (
    MaestroCreate,
    MaestroResponse,
    MejorarRequest,
    EvaluarRequest,
    ConsolidarRequest,
    PropuestaResponse,
    EvaluacionResponse,
    AprobarPropuestaRequest,
    RechazarPropuestaRequest,
)
from app.infrastructure.db.session import get_session
from app.infrastructure.db.repos import (
    ReporteRepo,
    ExtraccionRepo,
    KPIRepo,
    DocumentoMaestroRepo,
    PropuestaRepo,
    EvaluacionRepo,
)
from app.infrastructure.ml.assistente_llm import AssistenteInformesLLM

router = APIRouter(prefix="/ia", tags=["ia-informes"])

CHUNK_SIZE = 1024 * 1024


def _build_assistente() -> AssistenteInformesLLM:
    return AssistenteInformesLLM()


def _build_mejorar(session: Session) -> MejorarInforme:
    return MejorarInforme(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        propuesta_repo=PropuestaRepo(session),
        assistente=_build_assistente(),
    )


def _build_evaluar(session: Session) -> EvaluarInformeMaestro:
    return EvaluarInformeMaestro(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        maestro_repo=DocumentoMaestroRepo(session),
        evaluacion_repo=EvaluacionRepo(session),
        propuesta_repo=PropuestaRepo(session),
        assistente=_build_assistente(),
    )


def _build_consolidar(session: Session) -> ConsolidarInstitucional:
    return ConsolidarInstitucional(
        reporte_repo=ReporteRepo(session),
        extraccion_repo=ExtraccionRepo(session),
        kpi_reader=KPIRepo(session),
        propuesta_repo=PropuestaRepo(session),
        assistente=_build_assistente(),
    )


def _maestro_response(maestro) -> MaestroResponse:
    return MaestroResponse(
        id=maestro.id,
        nombre=maestro.nombre,
        tipo_informe=maestro.tipo_informe,
        periodo_origen=maestro.periodo_origen,
        contenido_texto=maestro.contenido_texto,
        secciones_esperadas=maestro.secciones_esperadas,
        activo=maestro.activo,
        creado_en=maestro.creado_en,
    )


def _propuesta_response(propuesta) -> PropuestaResponse:
    return PropuestaResponse(
        id=propuesta.id,
        reporte_id=propuesta.reporte_id,
        tipo=propuesta.tipo,
        periodo_inicio=propuesta.periodo_inicio,
        periodo_fin=propuesta.periodo_fin,
        reportes_incluidos=propuesta.reportes_incluidos,
        texto_original=propuesta.texto_original,
        texto_propuesto=propuesta.texto_propuesto,
        cambios=propuesta.cambios,
        estado=propuesta.estado,
        texto_editado_humano=propuesta.texto_editado_humano,
        motivo_rechazo=propuesta.motivo_rechazo,
        usuario_revisor=propuesta.usuario_revisor,
        modelo_llm_usado=propuesta.modelo_llm_usado,
        creado_en=propuesta.creado_en,
        aprobado_en=propuesta.aprobado_en,
    )


def _evaluacion_response(evaluacion) -> EvaluacionResponse:
    return EvaluacionResponse(
        id=evaluacion.id,
        reporte_id=evaluacion.reporte_id,
        documento_maestro_id=evaluacion.documento_maestro_id,
        puntaje_estructura=evaluacion.puntaje_estructura,
        puntaje_redaccion=evaluacion.puntaje_redaccion,
        puntaje_coherencia=evaluacion.puntaje_coherencia,
        puntaje_global=evaluacion.puntaje_global,
        secciones_esperadas=evaluacion.secciones_esperadas,
        secciones_presentes=evaluacion.secciones_presentes,
        secciones_omitidas=evaluacion.secciones_omitidas,
        secciones_extra=evaluacion.secciones_extra,
        parrafos_inconsistentes=evaluacion.parrafos_inconsistentes,
        veredicto=evaluacion.veredicto,
        resumen_analisis=evaluacion.resumen_analisis,
        modelo_llm_usado=evaluacion.modelo_llm_usado,
        creado_en=evaluacion.creado_en,
    )


def _es_pdf(filename: str | None) -> bool:
    return bool(filename) and Path(filename).name.lower().endswith(".pdf")


def _es_txt(filename: str | None) -> bool:
    return bool(filename) and Path(filename).name.lower().endswith(".txt")


def _extraer_texto_maestro(file: UploadFile) -> str:
    suffix = ".pdf" if _es_pdf(file.filename) else ".txt"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    try:
        while True:
            chunk = file.file.read(CHUNK_SIZE)
            if not chunk:
                break
            tmp.write(chunk)
        tmp.flush()
    except Exception as exc:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Error leyendo el archivo: {exc}")
    tmp.close()

    try:
        if suffix == ".pdf":
            from app.infrastructure.extraction.extractor import ExtractorRegular

            datos = ExtractorRegular().extract(tmp.name)
            texto = (datos.get("texto_completo") or "").strip()
        else:
            texto = Path(tmp.name).read_text(encoding="utf-8", errors="replace").strip()
        if not texto:
            raise HTTPException(
                status_code=400,
                detail="El archivo maestro no contiene texto útil",
            )
        return texto
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail=f"No se pudo extraer texto del maestro: {exc}"
        )
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@router.post("/maestros", status_code=201, response_model=MaestroResponse)
def crear_maestro_archivo(
    file: UploadFile = File(...),
    nombre: str | None = Form(None),
    tipo_informe: str = Form("institucional"),
    periodo_origen: str = Form(""),
    secciones_esperadas: str | None = Form(None),
    session: Session = Depends(get_session),
) -> MaestroResponse:
    if not (_es_pdf(file.filename) or _es_txt(file.filename)):
        raise HTTPException(
            status_code=400,
            detail="El documento maestro debe ser PDF o texto plano (.txt)",
        )
    try:
        secciones = json.loads(secciones_esperadas) if secciones_esperadas else []
        if not isinstance(secciones, list):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="secciones_esperadas debe ser una lista JSON de strings",
        )

    contenido = _extraer_texto_maestro(file)
    maestro = DocumentoMaestroRepo(session).save(
        DocumentoMaestro(
            nombre=nombre or Path(file.filename).name,
            tipo_informe=tipo_informe,
            periodo_origen=periodo_origen,
            contenido_texto=contenido,
            secciones_esperadas=[str(s) for s in secciones],
        )
    )
    return _maestro_response(maestro)


@router.post("/maestros/texto", status_code=201, response_model=MaestroResponse)
def crear_maestro_texto(
    solicitud: MaestroCreate = Body(...),
    session: Session = Depends(get_session),
) -> MaestroResponse:
    if not solicitud.contenido_texto.strip():
        raise HTTPException(status_code=400, detail="contenido_texto no puede estar vacío")
    maestro = DocumentoMaestroRepo(session).save(
        DocumentoMaestro(
            nombre=solicitud.nombre,
            tipo_informe=solicitud.tipo_informe,
            periodo_origen=solicitud.periodo_origen,
            contenido_texto=solicitud.contenido_texto,
            secciones_esperadas=solicitud.secciones_esperadas,
        )
    )
    return _maestro_response(maestro)


@router.get("/maestros", response_model=list[MaestroResponse])
def listar_maestros(
    session: Session = Depends(get_session),
) -> list[MaestroResponse]:
    return [_maestro_response(m) for m in DocumentoMaestroRepo(session).list_all()]


@router.get("/maestros/{maestro_id}", response_model=MaestroResponse)
def obtener_maestro(
    maestro_id: int,
    session: Session = Depends(get_session),
) -> MaestroResponse:
    maestro = DocumentoMaestroRepo(session).get_by_id(maestro_id)
    if maestro is None:
        raise HTTPException(status_code=404, detail="Documento maestro no encontrado")
    return _maestro_response(maestro)


@router.post("/mejorar", status_code=201, response_model=PropuestaResponse)
def mejorar_informe(
    solicitud: MejorarRequest = Body(...),
    session: Session = Depends(get_session),
) -> PropuestaResponse:
    try:
        propuesta = _build_mejorar(session).execute(solicitud.reporte_id)
    except (ReporteNoEncontradoError,) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (TextoExtraidoNoDisponibleError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error generando propuesta: {exc}")
    return _propuesta_response(propuesta)


@router.post("/evaluar", status_code=201, response_model=EvaluacionResponse)
def evaluar_informe(
    solicitud: EvaluarRequest = Body(...),
    session: Session = Depends(get_session),
) -> EvaluacionResponse:
    try:
        evaluacion = _build_evaluar(session).execute(
            solicitud.reporte_id, solicitud.documento_maestro_id
        )
    except (ReporteNoEncontradoError, MaestroNoEncontradoError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (TextoExtraidoNoDisponibleError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error evaluando informe: {exc}")
    return _evaluacion_response(evaluacion)


@router.post("/consolidar", status_code=201, response_model=PropuestaResponse)
def consolidar_institucional(
    solicitud: ConsolidarRequest = Body(...),
    session: Session = Depends(get_session),
) -> PropuestaResponse:
    if solicitud.tipo not in {"cuatrimestral", "anual"}:
        raise HTTPException(
            status_code=400,
            detail="tipo debe ser 'cuatrimestral' o 'anual'",
        )
    try:
        propuesta = _build_consolidar(session).execute(
            solicitud.periodo_inicio, solicitud.periodo_fin, solicitud.tipo
        )
    except (EvaluacionInformeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error consolidando informes: {exc}")
    return _propuesta_response(propuesta)


@router.get("/propuestas", response_model=list[PropuestaResponse])
def listar_propuestas(
    skip: int = 0,
    limit: int = 100,
    session: Session = Depends(get_session),
) -> list[PropuestaResponse]:
    return [
        _propuesta_response(p) for p in PropuestaRepo(session).list_all(skip, limit)
    ]


@router.get("/propuestas/{propuesta_id}", response_model=PropuestaResponse)
def obtener_propuesta(
    propuesta_id: int,
    session: Session = Depends(get_session),
) -> PropuestaResponse:
    propuesta = PropuestaRepo(session).get_by_id(propuesta_id)
    if propuesta is None:
        raise HTTPException(status_code=404, detail="Propuesta no encontrada")
    return _propuesta_response(propuesta)


@router.post(
    "/propuestas/{propuesta_id}/aprobar",
    status_code=200,
    response_model=PropuestaResponse,
)
def aprobar_propuesta(
    propuesta_id: int,
    solicitud: AprobarPropuestaRequest = Body(...),
    session: Session = Depends(get_session),
) -> PropuestaResponse:
    try:
        propuesta = GestionarPropuesta(
            PropuestaRepo(session), ReporteRepo(session)
        ).aprobar(
            propuesta_id,
            texto_editado=solicitud.texto_editado,
            usuario_revisor=solicitud.usuario_revisor,
        )
    except PropuestaNoEncontradaError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except GestionarPropuestaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error aprobando propuesta: {exc}")
    return _propuesta_response(propuesta)


@router.post(
    "/propuestas/{propuesta_id}/rechazar",
    status_code=200,
    response_model=PropuestaResponse,
)
def rechazar_propuesta(
    propuesta_id: int,
    solicitud: RechazarPropuestaRequest = Body(...),
    session: Session = Depends(get_session),
) -> PropuestaResponse:
    try:
        propuesta = GestionarPropuesta(
            PropuestaRepo(session), ReporteRepo(session)
        ).rechazar(
            propuesta_id,
            motivo=solicitud.motivo,
            usuario_revisor=solicitud.usuario_revisor,
        )
    except PropuestaNoEncontradaError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except GestionarPropuestaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Error rechazando propuesta: {exc}")
    return _propuesta_response(propuesta)


@router.get("/evaluaciones", response_model=list[EvaluacionResponse])
def listar_evaluaciones(
    skip: int = 0,
    limit: int = 100,
    session: Session = Depends(get_session),
) -> list[EvaluacionResponse]:
    return [
        _evaluacion_response(e)
        for e in EvaluacionRepo(session).list_all(skip, limit)
    ]


@router.get("/evaluaciones/{evaluacion_id}", response_model=EvaluacionResponse)
def obtener_evaluacion(
    evaluacion_id: int,
    session: Session = Depends(get_session),
) -> EvaluacionResponse:
    evaluacion = EvaluacionRepo(session).get_by_id(evaluacion_id)
    if evaluacion is None:
        raise HTTPException(status_code=404, detail="Evaluación no encontrada")
    return _evaluacion_response(evaluacion)