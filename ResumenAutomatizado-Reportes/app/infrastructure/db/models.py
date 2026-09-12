from datetime import datetime
from typing import Optional

from sqlmodel import SQLModel, Field
from sqlalchemy import Column, JSON


class Reporte(SQLModel, table=True):
    __tablename__ = "reportes"

    id: Optional[int] = Field(default=None, primary_key=True)
    nombre_archivo: str
    fecha_reporte: datetime
    periodo: str = Field(index=True)
    municipio_area: str
    hash_archivo: str = Field(index=True)
    estado_procesamiento: str = "pendiente"
    creado_en: datetime = Field(default_factory=datetime.now)


class Plantilla(SQLModel, table=True):
    __tablename__ = "plantillas"

    id: Optional[int] = Field(default=None, primary_key=True)
    nombre: str = Field(index=True)
    columnas_esperadas: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    patrones_regex: dict = Field(default_factory=dict, sa_column=Column(JSON))
    ejemplo_pdf: Optional[str] = None
    version: int = 1


class Extraccion(SQLModel, table=True):
    __tablename__ = "extracciones"

    id: Optional[int] = Field(default=None, primary_key=True)
    reporte_id: int = Field(index=True)
    datos_extraidos: dict = Field(default_factory=dict, sa_column=Column(JSON))
    confianza_ocr: float = 0.0
    tiempo_procesamiento: float = 0.0


class KPI(SQLModel, table=True):
    __tablename__ = "kpis"

    id: Optional[int] = Field(default=None, primary_key=True)
    reporte_id: int = Field(index=True)
    nombre_kpi: str = Field(index=True)
    valor: float
    unidad: str
    periodo: str = Field(index=True)
    calculado_en: datetime = Field(default_factory=datetime.now)


class Resumen(SQLModel, table=True):
    __tablename__ = "resumenes"

    id: Optional[int] = Field(default=None, primary_key=True)
    periodo_inicio: str
    periodo_fin: str
    reportes_incluidos: list[int] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    kpis_consolidados: dict = Field(default_factory=dict, sa_column=Column(JSON))
    texto_narrativo: str = ""
    modelo_llm_usado: str = ""
    creado_en: datetime = Field(default_factory=datetime.now)