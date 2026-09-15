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
    estado_aprobacion: str = "borrador"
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


class DocumentoMaestro(BaseModel):
    id: int | None = None
    nombre: str
    tipo_informe: str = "institucional"
    periodo_origen: str = ""
    contenido_texto: str
    secciones_esperadas: list[str] = []
    activo: bool = True
    creado_en: datetime = datetime.now()


class PropuestaIA(BaseModel):
    id: int | None = None
    reporte_id: int | None = None
    tipo: str
    periodo_inicio: str | None = None
    periodo_fin: str | None = None
    reportes_incluidos: list[int] = []
    texto_original: str = ""
    texto_propuesto: str = ""
    cambios: list[dict] = []
    estado: str = "propuesta"
    texto_editado_humano: str | None = None
    motivo_rechazo: str | None = None
    usuario_revisor: str | None = None
    modelo_llm_usado: str = ""
    creado_en: datetime = datetime.now()
    aprobado_en: datetime | None = None


class EvaluacionInforme(BaseModel):
    id: int | None = None
    reporte_id: int
    documento_maestro_id: int
    puntaje_estructura: float = 0.0
    puntaje_redaccion: float = 0.0
    puntaje_coherencia: float = 0.0
    puntaje_global: float = 0.0
    secciones_esperadas: list[str] = []
    secciones_presentes: list[str] = []
    secciones_omitidas: list[str] = []
    secciones_extra: list[str] = []
    parrafos_inconsistentes: list[dict] = []
    veredicto: str = "corregir"
    resumen_analisis: str = ""
    modelo_llm_usado: str = ""
    creado_en: datetime = datetime.now()


class MejoraInformeResultado(BaseModel):
    texto_mejorado: str = ""
    cambios: list[dict] = []


class EvaluacionResultado(BaseModel):
    puntaje_estructura: float = 0.0
    puntaje_redaccion: float = 0.0
    puntaje_coherencia: float = 0.0
    puntaje_global: float = 0.0
    secciones_esperadas: list[str] = []
    secciones_presentes: list[str] = []
    secciones_omitidas: list[str] = []
    secciones_extra: list[str] = []
    parrafos_inconsistentes: list[dict] = []
    veredicto: str = "corregir"
    resumen_analisis: str = ""


ESTADOS_APROBACION_REPORTE = {"borrador", "en_revision", "aprobado", "rechazado"}
ESTADOS_PROPUESTA = {"propuesta", "en_revision", "aprobado", "rechazado"}
