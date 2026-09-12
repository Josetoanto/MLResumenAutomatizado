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
