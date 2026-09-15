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
    estado_aprobacion: str = "borrador"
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


class DocumentoMaestro(SQLModel, table=True):
    __tablename__ = "documento_maestros"

    id: Optional[int] = Field(default=None, primary_key=True)
    nombre: str = Field(index=True)
    tipo_informe: str = "institucional"
    periodo_origen: str = ""
    contenido_texto: str = ""
    secciones_esperadas: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    activo: bool = True
    creado_en: datetime = Field(default_factory=datetime.now)


class PropuestaIA(SQLModel, table=True):
    __tablename__ = "propuestas_ia"

    id: Optional[int] = Field(default=None, primary_key=True)
    reporte_id: Optional[int] = Field(default=None, index=True)
    tipo: str = Field(index=True)
    periodo_inicio: Optional[str] = None
    periodo_fin: Optional[str] = None
    reportes_incluidos: list[int] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    texto_original: str = ""
    texto_propuesto: str = ""
    cambios: list[dict] = Field(default_factory=list, sa_column=Column(JSON))
    estado: str = "propuesta"
    texto_editado_humano: Optional[str] = None
    motivo_rechazo: Optional[str] = None
    usuario_revisor: Optional[str] = None
    modelo_llm_usado: str = ""
    creado_en: datetime = Field(default_factory=datetime.now)
    aprobado_en: Optional[datetime] = None


class EvaluacionInforme(SQLModel, table=True):
    __tablename__ = "evaluaciones_informes"

    id: Optional[int] = Field(default=None, primary_key=True)
    reporte_id: int = Field(index=True)
    documento_maestro_id: int
    puntaje_estructura: float = 0.0
    puntaje_redaccion: float = 0.0
    puntaje_coherencia: float = 0.0
    puntaje_global: float = 0.0
    secciones_esperadas: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    secciones_presentes: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    secciones_omitidas: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    secciones_extra: list[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    parrafos_inconsistentes: list[dict] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    veredicto: str = "corregir"
    resumen_analisis: str = ""
    modelo_llm_usado: str = ""
    creado_en: datetime = Field(default_factory=datetime.now)