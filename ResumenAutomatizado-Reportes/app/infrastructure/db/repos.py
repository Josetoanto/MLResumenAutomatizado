from datetime import datetime

from sqlmodel import Session, select, func

from app.domain.entities import (
    Reporte as ReporteDominio,
    Extraccion as ExtraccionDominio,
    KPI as KPIDominio,
    Resumen as ResumenDominio,
    Plantilla as PlantillaDominio,
)
from app.domain.ports import (
    IReporteRepo,
    IExtraccionRepo,
    IKPIRepo,
    IResumenRepo,
    IPlantillaRepo,
)
from app.infrastructure.db.models import (
    Reporte as ReporteModel,
    Extraccion as ExtraccionModel,
    KPI as KPIModel,
    Resumen as ResumenModel,
    Plantilla as PlantillaModel,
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