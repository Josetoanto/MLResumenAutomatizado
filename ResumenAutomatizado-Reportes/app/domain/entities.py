from datetime import date, datetime
from pydantic import BaseModel


class Reporte(BaseModel):
    id: int | None = None
    nombre_archivo: str
    fecha_reporte: date
    periodo: str
    municipio_area: str
    hash_archivo: str
    estado_procesamiento: str = "pendiente"
    creado_en: datetime = datetime.now()


class Plantilla(BaseModel):
    id: int | None = None
    nombre: str
    columnas_esperadas: list[str]
    patrones_regex: dict[str, str]
    ejemplo_pdf: str | None = None
    version: int = 1


class Extraccion(BaseModel):
    id: int | None = None
    reporte_id: int
    datos_extraidos: dict
    confianza_ocr: float
    tiempo_procesamiento: float


class KPI(BaseModel):
    id: int | None = None
    reporte_id: int
    nombre_kpi: str
    valor: float
    unidad: str
    periodo: str
    calculado_en: datetime = datetime.now()


class Resumen(BaseModel):
    id: int | None = None
    periodo_inicio: str
    periodo_fin: str
    reportes_incluidos: list[int]
    kpis_consolidados: dict
    texto_narrativo: str
    modelo_llm_usado: str
    creado_en: datetime = datetime.now()
