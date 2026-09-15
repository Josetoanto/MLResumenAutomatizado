from datetime import datetime

from sqlmodel import Session, select, func

from app.domain.entities import (
    Reporte as ReporteDominio,
    Extraccion as ExtraccionDominio,
    KPI as KPIDominio,
    Resumen as ResumenDominio,
    Plantilla as PlantillaDominio,
    DocumentoMaestro as DocumentoMaestroDominio,
    PropuestaIA as PropuestaIADominio,
    EvaluacionInforme as EvaluacionInformeDominio,
)
from app.domain.ports import (
    IReporteRepo,
    IExtraccionRepo,
    IKPIRepo,
    IResumenRepo,
    IPlantillaRepo,
    IDocumentoMaestroRepo,
    IPropuestaRepo,
    IEvaluacionRepo,
)
from app.infrastructure.db.models import (
    Reporte as ReporteModel,
    Extraccion as ExtraccionModel,
    KPI as KPIModel,
    Resumen as ResumenModel,
    Plantilla as PlantillaModel,
    DocumentoMaestro as DocumentoMaestroModel,
    PropuestaIA as PropuestaIAModel,
    EvaluacionInforme as EvaluacionInformeModel,
)


def _to_reporte(model: ReporteModel) -> ReporteDominio:
    return ReporteDominio(
        id=model.id,
        nombre_archivo=model.nombre_archivo,
        fecha_reporte=model.fecha_reporte.date(),
        periodo=model.periodo,
        municipio_area=model.municipio_area,
        hash_archivo=model.hash_archivo,
        estado_procesamiento=model.estado_procesamiento,
        estado_aprobacion=model.estado_aprobacion,
        creado_en=model.creado_en,
    )


def _to_model(reporte: ReporteDominio) -> ReporteModel:
    return ReporteModel(
        id=reporte.id,
        nombre_archivo=reporte.nombre_archivo,
        fecha_reporte=datetime.combine(reporte.fecha_reporte, datetime.min.time()),
        periodo=reporte.periodo,
        municipio_area=reporte.municipio_area,
        hash_archivo=reporte.hash_archivo,
        estado_procesamiento=reporte.estado_procesamiento,
        estado_aprobacion=reporte.estado_aprobacion,
        creado_en=reporte.creado_en,
    )


class ReporteRepo(IReporteRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, reporte: ReporteDominio) -> ReporteDominio:
        if reporte.id is not None and self._session.get(ReporteModel, reporte.id):
            existing = self._session.get(ReporteModel, reporte.id)
            existing.nombre_archivo = reporte.nombre_archivo
            existing.fecha_reporte = datetime.combine(
                reporte.fecha_reporte, datetime.min.time()
            )
            existing.periodo = reporte.periodo
            existing.municipio_area = reporte.municipio_area
            existing.hash_archivo = reporte.hash_archivo
            existing.estado_procesamiento = reporte.estado_procesamiento
            existing.estado_aprobacion = reporte.estado_aprobacion
            self._session.add(existing)
            self._session.commit()
            self._session.refresh(existing)
            return _to_reporte(existing)

        model = _to_model(reporte)
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return _to_reporte(model)

    def get_by_id(self, id: int) -> ReporteDominio | None:
        model = self._session.get(ReporteModel, id)
        return _to_reporte(model) if model else None

    def get_by_hash(self, hash_archivo: str) -> ReporteDominio | None:
        model = self._session.exec(
            select(ReporteModel).where(ReporteModel.hash_archivo == hash_archivo)
        ).first()
        return _to_reporte(model) if model else None

    def list_by_periodo(self, periodo: str) -> list[ReporteDominio]:
        models = self._session.exec(
            select(ReporteModel).where(ReporteModel.periodo == periodo)
        ).all()
        return [_to_reporte(m) for m in models]

    def list_all(self, skip: int = 0, limit: int = 100) -> list[ReporteDominio]:
        models = self._session.exec(
            select(ReporteModel).offset(skip).limit(limit)
        ).all()
        return [_to_reporte(m) for m in models]

    def count(self) -> int:
        return self._session.exec(
            select(func.count()).select_from(ReporteModel)
        ).one()


class ExtraccionRepo(IExtraccionRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, extraccion: ExtraccionDominio) -> ExtraccionDominio:
        model = ExtraccionModel(
            id=extraccion.id,
            reporte_id=extraccion.reporte_id,
            datos_extraidos=extraccion.datos_extraidos,
            confianza_ocr=extraccion.confianza_ocr,
            tiempo_procesamiento=extraccion.tiempo_procesamiento,
        )
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return self._to_entity(model)

    def get_by_reporte_id(self, reporte_id: int) -> ExtraccionDominio | None:
        model = self._session.exec(
            select(ExtraccionModel).where(
                ExtraccionModel.reporte_id == reporte_id
            )
        ).first()
        return self._to_entity(model) if model else None

    def delete_by_reporte_id(self, reporte_id: int) -> None:
        models = self._session.exec(
            select(ExtraccionModel).where(
                ExtraccionModel.reporte_id == reporte_id
            )
        ).all()
        for model in models:
            self._session.delete(model)
        self._session.commit()

    @staticmethod
    def _to_entity(model: ExtraccionModel) -> ExtraccionDominio:
        return ExtraccionDominio(
            id=model.id,
            reporte_id=model.reporte_id,
            datos_extraidos=model.datos_extraidos,
            confianza_ocr=model.confianza_ocr,
            tiempo_procesamiento=model.tiempo_procesamiento,
        )


class KPIRepo(IKPIRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, kpi: KPIDominio) -> KPIDominio:
        model = KPIModel(
            id=kpi.id,
            reporte_id=kpi.reporte_id,
            nombre_kpi=kpi.nombre_kpi,
            valor=kpi.valor,
            unidad=kpi.unidad,
            periodo=kpi.periodo,
            calculado_en=kpi.calculado_en,
        )
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return self._to_entity(model)

    def save_bulk(self, kpis: list[KPIDominio]) -> None:
        for kpi in kpis:
            self._session.add(
                KPIModel(
                    reporte_id=kpi.reporte_id,
                    nombre_kpi=kpi.nombre_kpi,
                    valor=kpi.valor,
                    unidad=kpi.unidad,
                    periodo=kpi.periodo,
                    calculado_en=kpi.calculado_en,
                )
            )
        self._session.commit()

    def get_by_periodo(self, periodo: str) -> list[KPIDominio]:
        models = self._session.exec(
            select(KPIModel).where(KPIModel.periodo == periodo)
        ).all()
        return [self._to_entity(m) for m in models]

    def get_tendencia(self, nombre_kpi: str, periods: int = 3) -> list[KPIDominio]:
        models = self._session.exec(
            select(KPIModel)
            .where(KPIModel.nombre_kpi == nombre_kpi)
            .order_by(KPIModel.periodo.desc())
            .limit(periods)
        ).all()
        return [self._to_entity(m) for m in reversed(models)]

    def delete_by_reporte_id(self, reporte_id: int) -> None:
        models = self._session.exec(
            select(KPIModel).where(KPIModel.reporte_id == reporte_id)
        ).all()
        for model in models:
            self._session.delete(model)
        self._session.commit()

    @staticmethod
    def _to_entity(model: KPIModel) -> KPIDominio:
        return KPIDominio(
            id=model.id,
            reporte_id=model.reporte_id,
            nombre_kpi=model.nombre_kpi,
            valor=model.valor,
            unidad=model.unidad,
            periodo=model.periodo,
            calculado_en=model.calculado_en,
        )


class ResumenRepo(IResumenRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, resumen: ResumenDominio) -> ResumenDominio:
        model = ResumenModel(
            id=resumen.id,
            periodo_inicio=resumen.periodo_inicio,
            periodo_fin=resumen.periodo_fin,
            reportes_incluidos=resumen.reportes_incluidos,
            kpis_consolidados=resumen.kpis_consolidados,
            texto_narrativo=resumen.texto_narrativo,
            modelo_llm_usado=resumen.modelo_llm_usado,
            creado_en=resumen.creado_en,
        )
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return self._to_entity(model)

    def get_by_id(self, id: int) -> ResumenDominio | None:
        model = self._session.get(ResumenModel, id)
        return self._to_entity(model) if model else None

    def list_all(self, skip: int = 0, limit: int = 100) -> list[ResumenDominio]:
        models = self._session.exec(
            select(ResumenModel).offset(skip).limit(limit)
        ).all()
        return [self._to_entity(m) for m in models]

    @staticmethod
    def _to_entity(model: ResumenModel) -> ResumenDominio:
        return ResumenDominio(
            id=model.id,
            periodo_inicio=model.periodo_inicio,
            periodo_fin=model.periodo_fin,
            reportes_incluidos=model.reportes_incluidos,
            kpis_consolidados=model.kpis_consolidados,
            texto_narrativo=model.texto_narrativo,
            modelo_llm_usado=model.modelo_llm_usado,
            creado_en=model.creado_en,
        )


class PlantillaRepo(IPlantillaRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, plantilla: PlantillaDominio) -> PlantillaDominio:
        model = PlantillaModel(
            id=plantilla.id,
            nombre=plantilla.nombre,
            columnas_esperadas=plantilla.columnas_esperadas,
            patrones_regex=plantilla.patrones_regex,
            ejemplo_pdf=plantilla.ejemplo_pdf,
            version=plantilla.version,
        )
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return self._to_entity(model)

    def get_by_nombre(self, nombre: str) -> PlantillaDominio | None:
        model = self._session.exec(
            select(PlantillaModel).where(PlantillaModel.nombre == nombre)
        ).first()
        return self._to_entity(model) if model else None

    def list_all(self) -> list[PlantillaDominio]:
        models = self._session.exec(select(PlantillaModel)).all()
        return [self._to_entity(m) for m in models]

    @staticmethod
    def _to_entity(model: PlantillaModel) -> PlantillaDominio:
        return PlantillaDominio(
            id=model.id,
            nombre=model.nombre,
            columnas_esperadas=model.columnas_esperadas,
            patrones_regex=model.patrones_regex,
            ejemplo_pdf=model.ejemplo_pdf,
            version=model.version,
        )


def _maestro_to_model(maestro: DocumentoMaestroDominio) -> DocumentoMaestroModel:
    return DocumentoMaestroModel(
        id=maestro.id,
        nombre=maestro.nombre,
        tipo_informe=maestro.tipo_informe,
        periodo_origen=maestro.periodo_origen,
        contenido_texto=maestro.contenido_texto,
        secciones_esperadas=maestro.secciones_esperadas,
        activo=maestro.activo,
        creado_en=maestro.creado_en,
    )


def _maestro_to_entity(model: DocumentoMaestroModel) -> DocumentoMaestroDominio:
    return DocumentoMaestroDominio(
        id=model.id,
        nombre=model.nombre,
        tipo_informe=model.tipo_informe,
        periodo_origen=model.periodo_origen,
        contenido_texto=model.contenido_texto,
        secciones_esperadas=model.secciones_esperadas,
        activo=model.activo,
        creado_en=model.creado_en,
    )


def _propuesta_to_model(propuesta: PropuestaIADominio) -> PropuestaIAModel:
    return PropuestaIAModel(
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


def _propuesta_to_entity(model: PropuestaIAModel) -> PropuestaIADominio:
    return PropuestaIADominio(
        id=model.id,
        reporte_id=model.reporte_id,
        tipo=model.tipo,
        periodo_inicio=model.periodo_inicio,
        periodo_fin=model.periodo_fin,
        reportes_incluidos=model.reportes_incluidos,
        texto_original=model.texto_original,
        texto_propuesto=model.texto_propuesto,
        cambios=model.cambios or [],
        estado=model.estado,
        texto_editado_humano=model.texto_editado_humano,
        motivo_rechazo=model.motivo_rechazo,
        usuario_revisor=model.usuario_revisor,
        modelo_llm_usado=model.modelo_llm_usado,
        creado_en=model.creado_en,
        aprobado_en=model.aprobado_en,
    )


def _evaluacion_to_model(
    evaluacion: EvaluacionInformeDominio,
) -> EvaluacionInformeModel:
    return EvaluacionInformeModel(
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


def _evaluacion_to_entity(
    model: EvaluacionInformeModel,
) -> EvaluacionInformeDominio:
    return EvaluacionInformeDominio(
        id=model.id,
        reporte_id=model.reporte_id,
        documento_maestro_id=model.documento_maestro_id,
        puntaje_estructura=model.puntaje_estructura,
        puntaje_redaccion=model.puntaje_redaccion,
        puntaje_coherencia=model.puntaje_coherencia,
        puntaje_global=model.puntaje_global,
        secciones_esperadas=model.secciones_esperadas,
        secciones_presentes=model.secciones_presentes,
        secciones_omitidas=model.secciones_omitidas,
        secciones_extra=model.secciones_extra,
        parrafos_inconsistentes=model.parrafos_inconsistentes or [],
        veredicto=model.veredicto,
        resumen_analisis=model.resumen_analisis,
        modelo_llm_usado=model.modelo_llm_usado,
        creado_en=model.creado_en,
    )


class DocumentoMaestroRepo(IDocumentoMaestroRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, maestro: DocumentoMaestroDominio) -> DocumentoMaestroDominio:
        model = _maestro_to_model(maestro)
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return _maestro_to_entity(model)

    def get_by_id(self, id: int) -> DocumentoMaestroDominio | None:
        model = self._session.get(DocumentoMaestroModel, id)
        return _maestro_to_entity(model) if model else None

    def get_activo(self) -> DocumentoMaestroDominio | None:
        model = self._session.exec(
            select(DocumentoMaestroModel)
            .where(DocumentoMaestroModel.activo.is_(True))
            .order_by(DocumentoMaestroModel.id.desc())
        ).first()
        return _maestro_to_entity(model) if model else None

    def list_all(self) -> list[DocumentoMaestroDominio]:
        models = self._session.exec(select(DocumentoMaestroModel)).all()
        return [_maestro_to_entity(m) for m in models]


class PropuestaRepo(IPropuestaRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(self, propuesta: PropuestaIADominio) -> PropuestaIADominio:
        if propuesta.id is not None and self._session.get(
            PropuestaIAModel, propuesta.id
        ):
            existing = self._session.get(PropuestaIAModel, propuesta.id)
            existing.reporte_id = propuesta.reporte_id
            existing.tipo = propuesta.tipo
            existing.periodo_inicio = propuesta.periodo_inicio
            existing.periodo_fin = propuesta.periodo_fin
            existing.reportes_incluidos = propuesta.reportes_incluidos
            existing.texto_original = propuesta.texto_original
            existing.texto_propuesto = propuesta.texto_propuesto
            existing.cambios = propuesta.cambios
            existing.estado = propuesta.estado
            existing.texto_editado_humano = propuesta.texto_editado_humano
            existing.motivo_rechazo = propuesta.motivo_rechazo
            existing.usuario_revisor = propuesta.usuario_revisor
            existing.modelo_llm_usado = propuesta.modelo_llm_usado
            existing.aprobado_en = propuesta.aprobado_en
            self._session.add(existing)
            self._session.commit()
            self._session.refresh(existing)
            return _propuesta_to_entity(existing)

        model = _propuesta_to_model(propuesta)
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return _propuesta_to_entity(model)

    def get_by_id(self, id: int) -> PropuestaIADominio | None:
        model = self._session.get(PropuestaIAModel, id)
        return _propuesta_to_entity(model) if model else None

    def list_by_reporte(self, reporte_id: int) -> list[PropuestaIADominio]:
        models = self._session.exec(
            select(PropuestaIAModel).where(
                PropuestaIAModel.reporte_id == reporte_id
            )
        ).all()
        return [_propuesta_to_entity(m) for m in models]

    def list_all(self, skip: int = 0, limit: int = 100) -> list[PropuestaIADominio]:
        models = self._session.exec(
            select(PropuestaIAModel).offset(skip).limit(limit)
        ).all()
        return [_propuesta_to_entity(m) for m in models]


class EvaluacionRepo(IEvaluacionRepo):
    def __init__(self, session: Session):
        self._session = session

    def save(
        self, evaluacion: EvaluacionInformeDominio
    ) -> EvaluacionInformeDominio:
        model = _evaluacion_to_model(evaluacion)
        self._session.add(model)
        self._session.commit()
        self._session.refresh(model)
        return _evaluacion_to_entity(model)

    def get_by_id(self, id: int) -> EvaluacionInformeDominio | None:
        model = self._session.get(EvaluacionInformeModel, id)
        return _evaluacion_to_entity(model) if model else None

    def list_by_reporte(self, reporte_id: int) -> list[EvaluacionInformeDominio]:
        models = self._session.exec(
            select(EvaluacionInformeModel).where(
                EvaluacionInformeModel.reporte_id == reporte_id
            )
        ).all()
        return [_evaluacion_to_entity(m) for m in models]

    def list_all(self, skip: int = 0, limit: int = 100) -> list[EvaluacionInformeDominio]:
        models = self._session.exec(
            select(EvaluacionInformeModel).offset(skip).limit(limit)
        ).all()
        return [_evaluacion_to_entity(m) for m in models]