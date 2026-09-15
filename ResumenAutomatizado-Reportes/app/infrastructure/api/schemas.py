from datetime import datetime
from pydantic import BaseModel, Field


class ReporteCreate(BaseModel):
    nombre_archivo: str
    periodo: str
    municipio_area: str


class ReporteResponse(BaseModel):
    id: int
    nombre_archivo: str
    fecha_reporte: str | None = None
    periodo: str
    municipio_area: str
    hash_archivo: str | None = None
    estado_procesamiento: str
    estado_aprobacion: str
    creado_en: datetime


class ExtraccionResponse(BaseModel):
    id: int
    reporte_id: int
    datos_extraidos: dict
    confianza_ocr: float
    tiempo_procesamiento: float


class KPIResponse(BaseModel):
    id: int
    reporte_id: int
    nombre_kpi: str
    valor: float
    unidad: str
    periodo: str
    calculado_en: datetime


class ResumenGenerarRequest(BaseModel):
    periodo_inicio: str
    periodo_fin: str


class ResumenResponse(BaseModel):
    id: int
    periodo_inicio: str
    periodo_fin: str
    reportes_incluidos: list[int]
    kpis_consolidados: dict
    texto_narrativo: str
    modelo_llm_usado: str
    creado_en: datetime


class KPIsResponse(BaseModel):
    kpis: list[KPIResponse]
    total: int


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    modelo: str
    stage: str


class ErrorDetail(BaseModel):
    detail: str


# --------------------------------------------------------------------------- IA POA

class AprobacionReporteRequest(BaseModel):
    estado: str


class MaestroCreate(BaseModel):
    nombre: str
    tipo_informe: str = "institucional"
    periodo_origen: str = ""
    contenido_texto: str
    secciones_esperadas: list[str] = []


class MaestroResponse(BaseModel):
    id: int
    nombre: str
    tipo_informe: str
    periodo_origen: str = ""
    contenido_texto: str
    secciones_esperadas: list[str]
    activo: bool
    creado_en: datetime


class MejorarRequest(BaseModel):
    reporte_id: int


class EvaluarRequest(BaseModel):
    reporte_id: int
    documento_maestro_id: int


class ConsolidarRequest(BaseModel):
    periodo_inicio: str
    periodo_fin: str
    tipo: str = "cuatrimestral"


class AprobarPropuestaRequest(BaseModel):
    texto_editado: str | None = None
    usuario_revisor: str | None = None


class RechazarPropuestaRequest(BaseModel):
    motivo: str
    usuario_revisor: str | None = None


class PropuestaResponse(BaseModel):
    id: int
    reporte_id: int | None
    tipo: str
    periodo_inicio: str | None
    periodo_fin: str | None
    reportes_incluidos: list[int]
    texto_original: str
    texto_propuesto: str
    cambios: list[dict]
    estado: str
    texto_editado_humano: str | None
    motivo_rechazo: str | None
    usuario_revisor: str | None
    modelo_llm_usado: str
    creado_en: datetime
    aprobado_en: datetime | None


class EvaluacionResponse(BaseModel):
    id: int
    reporte_id: int
    documento_maestro_id: int
    puntaje_estructura: float
    puntaje_redaccion: float
    puntaje_coherencia: float
    puntaje_global: float
    secciones_esperadas: list[str]
    secciones_presentes: list[str]
    secciones_omitidas: list[str]
    secciones_extra: list[str]
    parrafos_inconsistentes: list[dict]
    veredicto: str
    resumen_analisis: str
    modelo_llm_usado: str
    creado_en: datetime
