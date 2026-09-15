from abc import ABC, abstractmethod

from app.domain.entities import (
    Reporte,
    Extraccion,
    KPI,
    Resumen,
    Plantilla,
    DocumentoMaestro,
    PropuestaIA,
    EvaluacionInforme,
    MejoraInformeResultado,
    EvaluacionResultado,
)


class IReporteRepo(ABC):
    @abstractmethod
    def save(self, reporte: Reporte) -> Reporte: ...

    @abstractmethod
    def get_by_id(self, id: int) -> Reporte | None: ...

    @abstractmethod
    def get_by_hash(self, hash_archivo: str) -> Reporte | None: ...

    @abstractmethod
    def list_by_periodo(self, periodo: str) -> list[Reporte]: ...

    @abstractmethod
    def list_all(self, skip: int = 0, limit: int = 100) -> list[Reporte]: ...

    @abstractmethod
    def count(self) -> int: ...


class IExtraccionRepo(ABC):
    @abstractmethod
    def save(self, extraccion: Extraccion) -> Extraccion: ...

    @abstractmethod
    def get_by_reporte_id(self, reporte_id: int) -> Extraccion | None: ...

    @abstractmethod
    def delete_by_reporte_id(self, reporte_id: int) -> None: ...


class IKPIRepo(ABC):
    @abstractmethod
    def save(self, kpi: KPI) -> KPI: ...

    @abstractmethod
    def save_bulk(self, kpis: list[KPI]) -> None: ...

    @abstractmethod
    def get_by_periodo(self, periodo: str) -> list[KPI]: ...

    @abstractmethod
    def get_tendencia(self, nombre_kpi: str, periods: int = 3) -> list[KPI]: ...

    @abstractmethod
    def delete_by_reporte_id(self, reporte_id: int) -> None: ...


class IResumenRepo(ABC):
    @abstractmethod
    def save(self, resumen: Resumen) -> Resumen: ...

    @abstractmethod
    def get_by_id(self, id: int) -> Resumen | None: ...

    @abstractmethod
    def list_all(self, skip: int = 0, limit: int = 100) -> list[Resumen]: ...


class IPlantillaRepo(ABC):
    @abstractmethod
    def save(self, plantilla: Plantilla) -> Plantilla: ...

    @abstractmethod
    def get_by_nombre(self, nombre: str) -> Plantilla | None: ...

    @abstractmethod
    def list_all(self) -> list[Plantilla]: ...


class IExtractor(ABC):
    @abstractmethod
    def extract(self, pdf_path: str, parsed_pdf: object | None = None) -> dict: ...

    @abstractmethod
    def extract_with_confidence(
        self, pdf_path: str, parsed_pdf: object | None = None
    ) -> tuple[dict, float]: ...


class IResumenGenerator(ABC):
    @abstractmethod
    def generate(
        self,
        periodo_inicio: str,
        periodo_fin: str,
        datos: dict,
        kpis: list[dict],
    ) -> str: ...

    @abstractmethod
    def compare(
        self,
        datos_anterior: dict,
        kpis_anterior: list[dict],
        datos_actual: dict,
        kpis_actual: list[dict],
    ) -> str: ...


class IDocumentoMaestroRepo(ABC):
    @abstractmethod
    def save(self, maestro: DocumentoMaestro) -> DocumentoMaestro: ...

    @abstractmethod
    def get_by_id(self, id: int) -> DocumentoMaestro | None: ...

    @abstractmethod
    def get_activo(self) -> DocumentoMaestro | None: ...

    @abstractmethod
    def list_all(self) -> list[DocumentoMaestro]: ...


class IPropuestaRepo(ABC):
    @abstractmethod
    def save(self, propuesta: PropuestaIA) -> PropuestaIA: ...

    @abstractmethod
    def get_by_id(self, id: int) -> PropuestaIA | None: ...

    @abstractmethod
    def list_by_reporte(self, reporte_id: int) -> list[PropuestaIA]: ...

    @abstractmethod
    def list_all(self, skip: int = 0, limit: int = 100) -> list[PropuestaIA]: ...


class IEvaluacionRepo(ABC):
    @abstractmethod
    def save(self, evaluacion: EvaluacionInforme) -> EvaluacionInforme: ...

    @abstractmethod
    def get_by_id(self, id: int) -> EvaluacionInforme | None: ...

    @abstractmethod
    def list_by_reporte(self, reporte_id: int) -> list[EvaluacionInforme]: ...

    @abstractmethod
    def list_all(self, skip: int = 0, limit: int = 100) -> list[EvaluacionInforme]: ...


class IAssistenteInformes(ABC):
    @abstractmethod
    def mejorar_informe(
        self,
        texto_original: str,
        datos: dict | None = None,
    ) -> MejoraInformeResultado: ...

    @abstractmethod
    def evaluar_contra_maestro(
        self,
        texto_estudiante: str,
        secciones_esperadas: list[str],
        texto_maestro: str,
    ) -> EvaluacionResultado: ...

    @abstractmethod
    def consolidar_institucional(
        self,
        informes: list[dict],
        periodo_inicio: str,
        periodo_fin: str,
        tipo: str,
    ) -> str: ...
